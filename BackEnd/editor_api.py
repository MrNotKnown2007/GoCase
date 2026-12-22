"""REST API for workspaces, pages, blocks and page tables."""
from datetime import date
import math
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, func, or_, inspect, delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from db import User, get_async_session
from users import current_active_user
from editor_models import Workspace, Membership, Page, Favorite, Block, PageTable, TableColumn, TableRow, TableCell, StoredFile, PageVisit, FileActivity, PageGrant, PageVersion, VersionFile, now
from editor_schemas import (WorkspaceCreate, WorkspaceUpdate, Invite, RoleUpdate, PageCreate, PageUpdate,
                            PageMove, BlockCreate, BlockUpdate, BlockOrder, TableCreate, ColumnCreate, ColumnUpdate, Rename, CellUpdate, TableUpdate, TableAppearance)

from file_storage import discard
from page_history import ensure_baseline, record_version, save_content
from search_core import record_page_visit
from page_acl import page_role, page_roles, private_pages

router = APIRouter(tags=['editor'])
Session = Annotated[AsyncSession, Depends(get_async_session)]
Actor = Annotated[User, Depends(current_active_user)]


def data(obj):
    return {col.key: getattr(obj, col.key) for col in inspect(type(obj)).column_attrs}


def fail(code, detail):
    raise HTTPException(status_code=code, detail=detail)


async def find(db, model, key):
    obj = await db.get(model, key)
    if obj is None:
        fail(404, 'Resource not found')
    return obj


async def access(db, workspace_id, user, level='reader'):
    w = await find(db, Workspace, workspace_id)
    if w.owner_id == user.id:
        return w, 'owner'
    m = await db.get(Membership, (workspace_id, user.id))
    if m is None or not m.accepted or m.role not in ('editor', 'reader'):
        fail(404, 'Resource not found')
    if level == 'owner' or (level == 'editor' and m.role != 'editor'):
        fail(403, 'Insufficient permissions')
    return w, m.role


async def lock_workspace(db, workspace_id):
    # Serialize hierarchy changes on PostgreSQL. SQLite serializes writes itself.
    await db.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())


async def page_access(db, page_id, user, level='reader'):
    p = await find(db, Page, page_id)
    if p.deleted_at is not None:
        fail(404, 'Resource not found')
    role = await page_role(db, p, user.id)
    if role is None:
        fail(404, 'Resource not found')
    if (level == 'owner' and role != 'owner') or (level == 'editor' and role == 'reader'):
        fail(403, 'Insufficient permissions')
    if level != 'reader':
        await lock_workspace(db, p.workspace_id)
        await db.refresh(p)
        role = await page_role(db, p, user.id)
        if p.deleted_at is not None or role is None:
            fail(404, 'Resource not found')
        if (level == 'owner' and role != 'owner') or (level == 'editor' and role == 'reader'):
            fail(403, 'Insufficient permissions')
    return p


async def active_subtree(db, p):
    tree = select(Page.id).where(Page.id == p.id).cte('active_tree', recursive=True)
    return tree.union(select(Page.id).join(tree, Page.parent_id == tree.c.id).where(
        Page.workspace_id == p.workspace_id, Page.deleted_at.is_(None)))


async def check_subtree_editor(db, p, user):
    tree = await active_subtree(db, p)
    roles, _ = await page_roles(db, user.id, p.workspace_id)
    ids = list((await db.scalars(select(tree.c.id))).all())
    if any(roles.get(i) not in ('owner', 'editor') for i in ids):
        fail(403, 'Insufficient permissions for subtree')
    return tree


async def visible_page_data(db, p, user, include_content=True):
    result = data(p)
    result.pop('deletion_batch_id', None)
    result['role'] = await page_role(db, p, user.id)
    if p.parent_id is not None:
        parent = await db.get(Page, p.parent_id)
        if parent is None or parent.deleted_at is not None or await page_role(db, parent, user.id) is None:
            result['parent_id'] = None
    if not include_content:
        result.pop('content', None)
    return result


async def block_access(db, block_id, user, level='reader'):
    b = await find(db, Block, block_id)
    p = await page_access(db, b.page_id, user, level)
    if level != 'reader':
        b = await db.get(Block, block_id, populate_existing=True)
        if b is None:
            fail(404, 'Resource not found')
    return b, p


async def table_access(db, table_id, user, level='reader'):
    t = await find(db, PageTable, table_id)
    _, p = await block_access(db, t.block_id, user, level)
    if level != 'reader':
        t = await db.get(PageTable, table_id, populate_existing=True)
        if t is None:
            fail(404, 'Resource not found')
    return t, p


async def ordered(db, model, fk, parent_id):
    return list((await db.scalars(select(model).where(fk == parent_id).order_by(model.position, model.id))).all())


async def next_position(db, model, fk, parent_id):
    result = await db.scalar(select(func.max(model.position)).where(fk == parent_id))
    return 0 if result is None else result + 1


async def store(db, obj):
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return data(obj)


async def remove(db, obj):
    await db.delete(obj)
    await db.commit()
    return Response(status_code=204)


@router.post('/workspaces', status_code=201)
async def create_workspace(body: WorkspaceCreate, db: Session, user: Actor):
    w = Workspace(owner_id=user.id, **body.model_dump())
    return {**await store(db, w), 'role': 'owner'}


@router.get('/workspaces')
async def list_workspaces(db: Session, user: Actor):
    memberships = (await db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.accepted.is_(True), Membership.role.in_(['editor', 'reader'])))).all()
    roles = {m.workspace_id: m.role for m in memberships}
    stmt = select(Workspace).where(or_(Workspace.owner_id == user.id, Workspace.id.in_(list(roles)))).order_by(Workspace.created_at, Workspace.id)
    return [{**data(w), 'role': 'owner' if w.owner_id == user.id else roles[w.id]} for w in (await db.scalars(stmt)).all()]


@router.get('/workspaces/{workspace_id}')
async def get_workspace(workspace_id: UUID, db: Session, user: Actor):
    w, role = await access(db, workspace_id, user)
    return {**data(w), 'role': role}


@router.patch('/workspaces/{workspace_id}')
async def update_workspace(workspace_id: UUID, body: WorkspaceUpdate, db: Session, user: Actor):
    w, role = await access(db, workspace_id, user, 'owner')
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(w, key, value)
    return {**await store(db, w), 'role': role}


@router.delete('/workspaces/{workspace_id}', status_code=204)
async def delete_workspace(workspace_id: UUID, db: Session, user: Actor):
    await access(db, workspace_id, user, 'owner')
    await lock_workspace(db, workspace_id)
    w, _ = await access(db, workspace_id, user, 'owner')
    keys = (await db.scalars(select(StoredFile.storage_key)
        .join(Block, Block.id == StoredFile.block_id)
        .join(Page, Page.id == Block.page_id).where(Page.workspace_id == workspace_id))).all()
    version_keys = (await db.scalars(select(VersionFile.storage_key)
        .join(PageVersion, PageVersion.id == VersionFile.version_id)
        .join(Page, Page.id == PageVersion.page_id).where(Page.workspace_id == workspace_id))).all()
    response = await remove(db, w)
    for key in set(keys) | set(version_keys):
        discard(key)
    return response


@router.post('/workspaces/{workspace_id}/invitations', status_code=201)
async def invite_member(workspace_id: UUID, body: Invite, db: Session, user: Actor):
    w, _ = await access(db, workspace_id, user, 'owner')
    target = await db.scalar(select(User).where(func.lower(User.email) == str(body.email).lower(), User.is_active.is_(True)))
    if target is None:
        fail(404, 'Active user not found')
    if target.id == w.owner_id or await db.get(Membership, (workspace_id, target.id)) is not None:
        fail(409, 'User already belongs to workspace or has an invitation')
    return await store(db, Membership(workspace_id=workspace_id, user_id=target.id, role=body.role, accepted=False))


@router.get('/invitations')
async def list_invitations(db: Session, user: Actor):
    stmt = select(Membership, Workspace).join(Workspace, Membership.workspace_id == Workspace.id).where(Membership.user_id == user.id, Membership.accepted.is_(False))
    return [{**data(m), 'workspace_name': w.name} for m, w in (await db.execute(stmt)).all()]


@router.post('/invitations/{workspace_id}/accept')
async def accept_invitation(workspace_id: UUID, db: Session, user: Actor):
    m = await find(db, Membership, (workspace_id, user.id))
    m.accepted = True
    return await store(db, m)


@router.delete('/invitations/{workspace_id}', status_code=204)
async def decline_invitation(workspace_id: UUID, db: Session, user: Actor):
    m = await find(db, Membership, (workspace_id, user.id))
    if m.accepted:
        fail(409, 'Invitation already accepted')
    return await remove(db, m)


@router.get('/workspaces/{workspace_id}/members')
async def list_members(workspace_id: UUID, db: Session, user: Actor):
    w, _ = await access(db, workspace_id, user)
    owner = await find(db, User, w.owner_id)
    result = [{'user_id': owner.id, 'email': owner.email, 'full_name': owner.full_name, 'role': 'owner', 'accepted': True}]
    stmt = select(Membership, User).join(User, Membership.user_id == User.id).where(Membership.workspace_id == workspace_id)
    for m, u in (await db.execute(stmt)).all():
        # Only the owner sees pending invitations.
        if m.accepted or w.owner_id == user.id:
            result.append({**data(m), 'email': u.email, 'full_name': u.full_name})
    return result


@router.patch('/workspaces/{workspace_id}/members/{user_id}')
async def update_role(workspace_id: UUID, user_id: UUID, body: RoleUpdate, db: Session, user: Actor):
    await access(db, workspace_id, user, 'owner')
    await lock_workspace(db, workspace_id)
    m = await find(db, Membership, (workspace_id, user_id))
    m.role = body.role
    return await store(db, m)


@router.delete('/workspaces/{workspace_id}/members/{user_id}', status_code=204)
async def delete_member(workspace_id: UUID, user_id: UUID, db: Session, user: Actor):
    await access(db, workspace_id, user, 'owner')
    await lock_workspace(db, workspace_id)
    m = await find(db, Membership, (workspace_id, user_id))
    # Remove stale favorites so re-inviting won't restore old membership state.
    await db.execute(delete(PageVisit).where(PageVisit.user_id == user_id, PageVisit.page_id.in_(select(Page.id).where(Page.workspace_id == workspace_id))))
    file_ids = select(StoredFile.id).join(Block, Block.id == StoredFile.block_id).join(Page, Page.id == Block.page_id).where(Page.workspace_id == workspace_id)
    await db.execute(delete(FileActivity).where(FileActivity.user_id == user_id, FileActivity.file_id.in_(file_ids)))
    await db.execute(delete(Favorite).where(Favorite.user_id == user_id, Favorite.page_id.in_(select(Page.id).where(Page.workspace_id == workspace_id))))
    return await remove(db, m)


async def validate_parent(db, workspace_id, parent_id, moving_id=None):
    seen = {moving_id} if moving_id is not None else set()
    while parent_id is not None:
        if parent_id in seen:
            fail(400, 'Page hierarchy cannot contain cycles')
        seen.add(parent_id)
        parent = await db.get(Page, parent_id)
        if parent is None or parent.workspace_id != workspace_id or parent.deleted_at is not None:
            fail(400, 'Parent must belong to this workspace')
        parent_id = parent.parent_id


@router.post('/workspaces/{workspace_id}/pages', status_code=201)
async def create_page(workspace_id: UUID, body: PageCreate, db: Session, user: Actor):
    await access(db, workspace_id, user, 'editor')
    await lock_workspace(db, workspace_id)
    await access(db, workspace_id, user, 'editor')
    await validate_parent(db, workspace_id, body.parent_id)
    if body.parent_id is not None:
        parent = await page_access(db, body.parent_id, user, 'editor')
        # Only the workspace owner creates/moves under a private branch.
        private = private_pages(workspace_id)
        if await page_role(db, parent, user.id) != 'owner' and await db.scalar(select(private.c.id).where(private.c.id == parent.id)) is not None:
            fail(403, 'Only the owner can create pages in a private branch')
    page = Page(workspace_id=workspace_id, **body.model_dump())
    db.add(page)
    await db.flush()
    await record_version(db, page, user.id, 'create')
    await db.commit()
    return data(page)


@router.get('/workspaces/{workspace_id}/pages')
async def list_pages(workspace_id: UUID, db: Session, user: Actor):
    roles, _ = await page_roles(db, user.id, workspace_id)
    if not roles:
        await access(db, workspace_id, user)
    stmt = select(Page).where(Page.workspace_id == workspace_id, Page.deleted_at.is_(None),
                              Page.id.in_(roles)).order_by(Page.created_at, Page.id)
    pages = list((await db.scalars(stmt)).all())
    visible = {p.id for p in pages}
    return [{**{k: v for k, v in data(p).items() if k not in ('content', 'deletion_batch_id')},
             'parent_id': p.parent_id if p.parent_id in visible else None,
             'role': roles[p.id]} for p in pages]

@router.get('/pages/{page_id}')
async def get_page(page_id: UUID, db: Session, user: Actor):
    p = await page_access(db, page_id, user)
    await record_page_visit(db, p.id, user.id)
    return await visible_page_data(db, p, user)


@router.patch('/pages/{page_id}')
async def update_page(page_id: UUID, body: PageUpdate, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    await ensure_baseline(db, p)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(p, key, value)
    await save_content(db, p, user)
    return await visible_page_data(db, p, user)


@router.patch('/pages/{page_id}/move')
async def move_page(page_id: UUID, body: PageMove, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    _, workspace_role = await access(db, p.workspace_id, user, 'editor')
    await validate_parent(db, p.workspace_id, body.parent_id, p.id)
    await check_subtree_editor(db, p, user)
    if body.parent_id is not None:
        await page_access(db, body.parent_id, user, 'editor')
    if workspace_role != 'owner':
        private = private_pages(p.workspace_id)
        if await db.scalar(select(private.c.id).where(private.c.id.in_([p.id, body.parent_id]))) is not None:
            fail(403, 'Only the owner can move private branches')
    p.parent_id = body.parent_id
    await store(db, p)
    return await visible_page_data(db, p, user)


@router.delete('/pages/{page_id}', status_code=204)
async def delete_page(page_id: UUID, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    # Preserve the whole active subtree. Previously deleted branches retain
    # their own batch and are not accidentally restored with this deletion.
    tree = await check_subtree_editor(db, p, user)
    stamp = now()
    await db.execute(update(Page).where(Page.id.in_(select(tree.c.id)), Page.deleted_at.is_(None)).values(
        deleted_at=stamp, deletion_batch_id=uuid4(), updated_at=stamp).execution_options(synchronize_session=False))
    await db.commit()
    return Response(status_code=204)


@router.put('/pages/{page_id}/favorite', status_code=204)
async def add_favorite(page_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user)
    if await db.get(Favorite, (page_id, user.id)) is None:
        db.add(Favorite(page_id=page_id, user_id=user.id))
        await db.commit()
    return Response(status_code=204)


@router.delete('/pages/{page_id}/favorite', status_code=204)
async def delete_favorite(page_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user)
    f = await db.get(Favorite, (page_id, user.id))
    if f is not None:
        return await remove(db, f)
    return Response(status_code=204)


@router.get('/favorites')
async def list_favorites(db: Session, user: Actor):
    roles, _ = await page_roles(db, user.id)
    stmt = select(Page).join(Favorite, Favorite.page_id == Page.id).where(
        Favorite.user_id == user.id, Page.deleted_at.is_(None), Page.id.in_(roles))
    pages = list((await db.scalars(stmt)).all())
    return [await visible_page_data(db, p, user, include_content=False) for p in pages]

@router.get('/pages/{page_id}/blocks')
async def list_blocks(page_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user)
    # Current Flutter opens pages via this endpoint, not GET /pages/{id}.
    await record_page_visit(db, page_id, user.id)
    blocks = await ordered(db, Block, Block.page_id, page_id)
    tables = (await db.scalars(select(PageTable).where(PageTable.block_id.in_([b.id for b in blocks])))).all()
    table_ids = {t.block_id: t.id for t in tables}
    return [{**data(b), 'table_id': table_ids.get(b.id)} for b in blocks]


@router.post('/pages/{page_id}/blocks', status_code=201)
async def create_block(page_id: UUID, body: BlockCreate, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    await ensure_baseline(db, p)
    b = Block(page_id=page_id, position=await next_position(db, Block, Block.page_id, page_id), **body.model_dump())
    db.add(b)
    await save_content(db, p, user)
    return {**data(b), 'table_id': None}


@router.patch('/blocks/{block_id}')
async def update_block(block_id: UUID, body: BlockUpdate, db: Session, user: Actor):
    b, p = await block_access(db, block_id, user, 'editor')
    await ensure_baseline(db, p)
    attached = await db.scalar(select(StoredFile).where(StoredFile.block_id == b.id))
    content = dict(b.content if body.content is None else body.content)
    # Legacy clients send only content. Preserve existing color settings.
    if 'style' not in content and 'style' in b.content:
        content['style'] = b.content['style']
    if body.style is not None:
        changes = body.style.model_dump(exclude_unset=True)
        if changes:
            content['style'] = {k: v for k, v in
                                {**content.get('style', {}), **changes}.items() if v is not None}
        else:
            content['style'] = {}
    if attached:
        # Keep server-owned fields when changing layout or caption.
        content.update(file_id=str(attached.id), name=attached.original_name,
                            url=f'/files/{attached.id}/content')
    b.content = content
    t = await db.scalar(select(PageTable).where(PageTable.block_id == b.id)) if b.type == 'table' else None
    await save_content(db, p, user)
    return {**data(b), 'table_id': t.id if t else None}


@router.delete('/blocks/{block_id}', status_code=204)
async def delete_block(block_id: UUID, db: Session, user: Actor):
    b, p = await block_access(db, block_id, user, 'editor')
    await ensure_baseline(db, p)
    # A previous version still references the immutable attachment blob.
    await db.delete(b)
    await save_content(db, p, user)
    return Response(status_code=204)


@router.put('/pages/{page_id}/blocks/order')
async def reorder_blocks(page_id: UUID, body: BlockOrder, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    blocks = await ordered(db, Block, Block.page_id, page_id)
    by_id = {b.id: b for b in blocks}
    if len(body.block_ids) != len(blocks) or set(body.block_ids) != set(by_id):
        fail(400, 'Provide every block of this page exactly once')
    await ensure_baseline(db, p)
    for i, block_id in enumerate(body.block_ids):
        by_id[block_id].position = i
    await save_content(db, p, user)
    return {'block_ids': body.block_ids}


async def table_data(db, t):
    columns = await ordered(db, TableColumn, TableColumn.table_id, t.id)
    rows = await ordered(db, TableRow, TableRow.table_id, t.id)
    cells = (await db.scalars(select(TableCell).where(TableCell.table_id == t.id, TableCell.row_id.in_([r.id for r in rows]), TableCell.column_id.in_([c.id for c in columns])))).all()
    values = {r.id: {} for r in rows}
    for cell in cells:
        values[cell.row_id][str(cell.column_id)] = cell.value
    return {**data(t), 'columns': [data(c) for c in columns], 'rows': [{**data(r), 'cells': values[r.id]} for r in rows]}


@router.post('/pages/{page_id}/tables', status_code=201)
async def create_table(page_id: UUID, body: TableCreate, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'editor')
    await ensure_baseline(db, p)
    b = Block(page_id=page_id, type='table', content={}, position=await next_position(db, Block, Block.page_id, page_id))
    db.add(b)
    await db.flush()
    t = PageTable(block_id=b.id, name=body.name,
                  appearance=body.appearance.model_dump(exclude_none=True) if body.appearance else {})
    db.add(t)
    await db.flush()
    for i, col in enumerate(body.columns):
        db.add(TableColumn(table_id=t.id, position=i, **col.model_dump()))
    for i in range(body.row_count):
        db.add(TableRow(table_id=t.id, position=i))
    await save_content(db, p, user)
    return await table_data(db, t)


@router.get('/tables/{table_id}')
async def get_table(table_id: UUID, db: Session, user: Actor):
    t, _ = await table_access(db, table_id, user)
    return await table_data(db, t)


@router.patch('/tables/{table_id}')
async def rename_table(table_id: UUID, body: TableUpdate, db: Session, user: Actor):
    t, p = await table_access(db, table_id, user, 'editor')
    await ensure_baseline(db, p)
    if body.name is not None:
        t.name = body.name
    if body.appearance is not None:
        changes = body.appearance.model_dump(exclude_unset=True)
        t.appearance = (TableAppearance.model_validate({**t.appearance, **changes}).model_dump(exclude_none=True)
                        if changes else {})
    await save_content(db, p, user)
    return data(t)


@router.delete('/tables/{table_id}', status_code=204)
async def delete_table(table_id: UUID, db: Session, user: Actor):
    t, p = await table_access(db, table_id, user, 'editor')
    b = await find(db, Block, t.block_id)
    await ensure_baseline(db, p)
    await db.delete(b)
    await save_content(db, p, user)
    return Response(status_code=204)


@router.post('/tables/{table_id}/columns', status_code=201)
async def create_column(table_id: UUID, body: ColumnCreate, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    await ensure_baseline(db, p)
    c = TableColumn(table_id=table_id, position=await next_position(db, TableColumn, TableColumn.table_id, table_id), **body.model_dump())
    db.add(c)
    await save_content(db, p, user)
    return data(c)


async def in_table(db, model, item_id, table_id):
    obj = await find(db, model, item_id)
    if obj.table_id != table_id:
        fail(404, 'Resource not found in this table')
    return obj


@router.patch('/tables/{table_id}/columns/{column_id}')
async def rename_column(table_id: UUID, column_id: UUID, body: ColumnUpdate, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    c = await in_table(db, TableColumn, column_id, table_id)
    await ensure_baseline(db, p)
    changes = body.model_dump(exclude_unset=True)
    target_type = changes.get('type', c.type)
    options = changes.get('options', c.options if target_type == c.type else [])
    try:
        definition = ColumnCreate(name=changes.get('name', c.name), type=target_type, options=options)
    except ValueError:
        fail(422, 'Проверьте тип столбца и варианты выбора.')
    # Renaming alone does not require reading or converting every cell.
    cells = []
    if definition.type != c.type or definition.options != c.options:
        cells = (await db.scalars(select(TableCell).where(TableCell.column_id == c.id, TableCell.table_id == table_id))).all()
    converted = []
    for cell in cells:
        value = cell.value
        if value is not None and target_type != c.type:
            if target_type == 'text':
                value = str(value)
            elif target_type == 'number' and isinstance(value, str):
                try:
                    value = float(value.replace(',', '.'))
                except ValueError:
                    fail(422, 'Столбец содержит значения, которые нельзя преобразовать в число.')
        try:
            validate_cell(definition, value)
        except HTTPException:
            fail(422, 'Значения столбца несовместимы с новым типом или вариантами выбора. Сначала исправьте ячейки.')
        converted.append(value)
    c.name, c.type, c.options = definition.name, definition.type, definition.options
    for cell, value in zip(cells, converted):
        cell.value = value
    await save_content(db, p, user)
    return data(c)


@router.delete('/tables/{table_id}/columns/{column_id}', status_code=204)
async def delete_column(table_id: UUID, column_id: UUID, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    c = await in_table(db, TableColumn, column_id, table_id)
    await ensure_baseline(db, p)
    await db.delete(c)
    await save_content(db, p, user)
    return Response(status_code=204)


@router.post('/tables/{table_id}/rows', status_code=201)
async def create_row(table_id: UUID, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    await ensure_baseline(db, p)
    row = TableRow(table_id=table_id, position=await next_position(db, TableRow, TableRow.table_id, table_id))
    db.add(row)
    await save_content(db, p, user)
    return {**data(row), 'cells': {}}


@router.delete('/tables/{table_id}/rows/{row_id}', status_code=204)
async def delete_row(table_id: UUID, row_id: UUID, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    r = await in_table(db, TableRow, row_id, table_id)
    await ensure_baseline(db, p)
    await db.delete(r)
    await save_content(db, p, user)
    return Response(status_code=204)


def validate_cell(column, value):
    if value is None:
        return
    valid = False
    if column.type == 'text':
        valid = isinstance(value, str)
    elif column.type == 'number':
        valid = type(value) in (int, float) and (type(value) is int or math.isfinite(value))
    elif column.type == 'date' and isinstance(value, str):
        try:
            valid = date.fromisoformat(value).isoformat() == value
        except ValueError:
            pass
    elif column.type == 'select':
        valid = isinstance(value, str) and value in column.options
    if not valid:
        fail(422, f'Invalid value for column type {column.type}')


@router.put('/tables/{table_id}/rows/{row_id}/cells/{column_id}')
async def update_cell(table_id: UUID, row_id: UUID, column_id: UUID, body: CellUpdate, db: Session, user: Actor):
    _, p = await table_access(db, table_id, user, 'editor')
    await in_table(db, TableRow, row_id, table_id)
    c = await in_table(db, TableColumn, column_id, table_id)
    validate_cell(c, body.value)
    cell = await db.get(TableCell, (row_id, column_id))
    await ensure_baseline(db, p)
    if body.value is None:
        if cell is not None:
            await db.delete(cell)
    elif cell is None:
        db.add(TableCell(row_id=row_id, column_id=column_id, table_id=table_id, value=body.value))
    else:
        cell.value = body.value
    await save_content(db, p, user)
    return {'row_id': row_id, 'column_id': column_id, 'value': body.value}
