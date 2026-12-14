"""Search and personal document collections using the unified page ACL."""
from collections import defaultdict
from datetime import timedelta
from os import getenv
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from sqlalchemy import select, update, delete, func

from editor_api import Actor, Session, fail, find, lock_workspace, page_access, data, store
from db import User
from page_acl import page_roles, page_role, private_pages
from editor_schemas import Invite, PagePrivacy
from editor_models import (Workspace, Membership, Page, PageVisit, Favorite, Block,
                           PageTable, TableColumn, TableCell, StoredFile, FileActivity, PageGrant, now)
from search_core import words, text_values, find_matches, utc, record_file_visit, upsert_activity

router = APIRouter(tags=['search'])
Scope = Literal['all', 'title', 'content']
Category = Literal['recent', 'favorites', 'private', 'shared', 'deleted']
QueryText = Annotated[str, Query(max_length=200)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
TRASH_DAYS = int(getenv("TRASH_RETENTION_DAYS", "30"))
if TRASH_DAYS < 1:
    raise ValueError("TRASH_RETENTION_DAYS must be a positive integer")


def query_terms(q, required=False):
    if '\x00' in q or any(0xD800 <= ord(c) <= 0xDFFF for c in q):
        fail(422, 'Invalid search query')
    terms = words(q)
    if required and not terms:
        fail(422, 'Search query must not be empty')
    return terms


async def workspace_scope(db, user, workspace_id):
    membership = select(Membership.workspace_id).where(
        Membership.user_id == user.id, Membership.accepted.is_(True),
        Membership.role.in_(['editor', 'reader']))
    stmt = select(Workspace).where((Workspace.owner_id == user.id) | Workspace.id.in_(membership))
    if workspace_id is not None:
        stmt = stmt.where(Workspace.id == workspace_id)
    normal = {w.id: w for w in (await db.scalars(stmt)).all()}
    workspace_roles = dict((await db.execute(select(Membership.workspace_id, Membership.role).where(
        Membership.user_id == user.id, Membership.accepted.is_(True),
        Membership.role.in_(['editor', 'reader']), Membership.workspace_id.in_(normal)))).all())
    workspace_roles.update({w.id: 'owner' for w in normal.values() if w.owner_id == user.id})
    roles, page_workspaces = await page_roles(db, user.id, workspace_id)
    if workspace_id is not None and workspace_id not in normal and workspace_id not in page_workspaces:
        fail(404, 'Resource not found')
    ws = dict(normal)
    missing = page_workspaces - set(ws)
    if missing:
        ws.update({w.id: w for w in (await db.scalars(select(Workspace).where(Workspace.id.in_(missing)))).all()})
    return ws, workspace_roles, roles


def page_item(p, ws, role):
    return {'kind': 'page', 'id': p.id, 'page_id': p.id, 'workspace_id': p.workspace_id,
            'workspace_name': ws.name, 'parent_id': p.parent_id, 'title': p.title,
            'is_private': p.is_private,
            'role': role, 'updated_at': utc(p.updated_at), 'deleted_at': utc(p.deleted_at)}


def file_item(f, p, ws, role):
    return {'kind': 'file', 'id': f.id, 'file_id': f.id, 'page_id': p.id,
            'workspace_id': p.workspace_id, 'workspace_name': ws.name,
            'block_id': f.block_id, 'title': f.original_name, 'role': role,
            'mime_type': f.mime_type, 'size_bytes': f.size_bytes,
            'updated_at': utc(f.created_at), 'deleted_at': utc(p.deleted_at)}


def workspace_item(w, role):
    return {'kind': 'workspace', 'id': w.id, 'workspace_id': w.id,
            'title': w.name, 'role': role, 'updated_at': utc(w.created_at)}


def envelope(items, limit, offset):
    return {'items': items[offset:offset + limit], 'total': len(items),
            'limit': limit, 'offset': offset}


def chunks(ids, size=200):
    for i in range(0, len(ids), size):
        yield ids[i:i+size]


async def load_documents(db, ws, roles, user, category=None):
    ids = list(roles)
    if category == 'deleted':
        ids = [i for i in ids if roles[i] in ('owner', 'editor')]
    elif category == 'private':
        # Owner-only pages, either explicitly private (including descendants)
        # or in a personal workspace without accepted participants.
        ids = [i for i in ids if roles[i] == 'owner']
        shared_workspaces = select(Membership.workspace_id).where(Membership.accepted.is_(True))
        granted = select(PageGrant.page_id)
        private = private_pages()
        ids = list((await db.scalars(select(Page.id).where(Page.id.in_(ids),
            ~Page.id.in_(granted), (Page.id.in_(select(private.c.id)) | ~Page.workspace_id.in_(shared_workspaces))))).all())
    elif category == 'shared':
        ids = [i for i in ids if roles[i] != 'owner']
    pages = {}
    for batch in chunks(ids):
        stmt = select(Page).where(Page.id.in_(batch))
        if category == 'deleted':
            stmt = stmt.where(Page.deleted_at >= now() - timedelta(days=TRASH_DAYS))
        else:
            stmt = stmt.where(Page.deleted_at.is_(None))
        pages.update({p.id: p for p in (await db.scalars(stmt)).all()})
    files = []
    for batch in chunks(list(pages)):
        files.extend((await db.execute(select(StoredFile, Block.page_id).join(
            Block, StoredFile.block_id == Block.id).where(Block.page_id.in_(batch)))).all())
    return pages, files


async def content_fields(db, pages, files, scope):
    result = defaultdict(list)
    if scope != 'content':
        for p in pages.values():
            result[p.id].append(('title', p.title, {}))
    if scope == 'title':
        return result
    for p in pages.values():
        result[p.id].append(('content', p.content, {}))
    for f, pid in files:
        result[pid].append(('file_name', f.original_name, {'file_id': f.id, 'block_id': f.block_id}))
    for batch in chunks(list(pages)):
        blocks = (await db.scalars(select(Block).where(Block.page_id.in_(batch)).order_by(
            Block.page_id, Block.position, Block.id))).all()
        for b in blocks:
            for text in text_values(b.content):
                result[b.page_id].append(('block', text, {'block_id': b.id}))
        tables = (await db.execute(select(PageTable, Block.page_id).join(Block, PageTable.block_id == Block.id)
                                  .where(Block.page_id.in_(batch)))).all()
        for t, pid in tables:
            result[pid].append(('table_name', t.name, {'table_id': t.id, 'block_id': t.block_id}))
        table_pages = {t.id: (pid, t.block_id) for t, pid in tables}
        for table_batch in chunks(list(table_pages)):
            columns = (await db.scalars(select(TableColumn).where(TableColumn.table_id.in_(table_batch)))).all()
            for c in columns:
                pid, bid = table_pages[c.table_id]
                result[pid].append(('column_name', c.name, {'table_id': c.table_id, 'block_id': bid, 'column_id': c.id}))
            cells = (await db.scalars(select(TableCell).where(TableCell.table_id.in_(table_batch)))).all()
            for c in cells:
                pid, bid = table_pages[c.table_id]
                for text in text_values(c.value):
                    result[pid].append(('cell', text, {'table_id': c.table_id, 'block_id': bid,
                                                      'row_id': c.row_id, 'column_id': c.column_id}))
    return result


def apply_query(item, fields, terms):
    if not terms:
        return item
    matches = find_matches(fields, terms)
    if matches:
        return {**item, 'matches': matches}
    return None


@router.get('/search')
async def search(db: Session, user: Actor, q: QueryText, workspace_id: UUID | None = None,
                 scope: Scope = 'all', limit: Limit = 30, offset: Offset = 0):
    """Search active accessible workspaces/pages/file names. Matches are literal words."""
    terms = query_terms(q, required=True)
    ws, workspace_roles, roles = await workspace_scope(db, user, workspace_id)
    pages, files = await load_documents(db, ws, roles, user)
    fields = await content_fields(db, pages, files, scope)
    items = []
    for wid in workspace_roles:
        w = ws[wid]
        wf = []
        if scope != 'content':
            wf.append(('title', w.name, {}))
        if scope != 'title':
            wf.append(('description', w.description, {}))
        item = apply_query(workspace_item(w, workspace_roles[w.id]), wf, terms)
        if item is not None:
            items.append(item)
    for p in pages.values():
        item = apply_query(page_item(p, ws[p.workspace_id], roles[p.id]), fields[p.id], terms)
        if item is not None:
            items.append(item)
    if scope != 'content':
        for f, pid in files:
            p = pages[pid]
            item = apply_query(file_item(f, p, ws[p.workspace_id], roles[p.id]),
                               [('title', f.original_name, {})], terms)
            if item is not None:
                items.append(item)
    for item in items:
        if item['kind'] == 'page' and item.get('parent_id') not in roles:
            item['parent_id'] = None
    # Stable deterministic ranking: matches in titles first; then kind/name/id.
    items.sort(key=lambda i: (not any(m['field'] == 'title' for m in i['matches']),
                              i['kind'], i['title'].casefold(), str(i['id'])))
    return envelope(items, limit, offset)


@router.get('/documents')
async def documents(db: Session, user: Actor, category: Category, q: QueryText = '',
                    workspace_id: UUID | None = None, limit: Limit = 30, offset: Offset = 0):
    """Personal lists and the configured recent trash. Optional query searches within a list."""
    terms = query_terms(q)
    ws, workspace_roles, roles = await workspace_scope(db, user, workspace_id)
    pages, files = await load_documents(db, ws, roles, user, category)
    if category in ('recent', 'favorites'):
        activity = {}
        page_visits = {}
        favorites = set()
        for batch in chunks(list(pages)):
            if category == 'recent':
                page_visits.update((await db.execute(select(PageVisit.page_id, PageVisit.opened_at).where(
                    PageVisit.user_id == user.id, PageVisit.page_id.in_(batch)))).all())
            else:
                favorites.update((await db.scalars(select(Favorite.page_id).where(
                    Favorite.user_id == user.id, Favorite.page_id.in_(batch)))).all())
        for batch in chunks([f.id for f, _ in files]):
            activity.update({a.file_id: a for a in (await db.scalars(select(FileActivity).where(
                FileActivity.user_id == user.id, FileActivity.file_id.in_(batch)))).all()})
        if category == 'recent':
            selected_pages = set(page_visits)
            selected_files = {i for i, a in activity.items() if a.opened_at is not None}
        else:
            selected_pages = favorites
            selected_files = {i for i, a in activity.items() if a.favorite}
    else:
        selected_pages = set(pages)
        selected_files = {f.id for f, _ in files}
    fields = await content_fields(db, pages, files, 'all') if terms else defaultdict(list)
    items = []
    for pid in selected_pages:
        p = pages[pid]
        item = page_item(p, ws[p.workspace_id], roles[p.id])
        if category == 'recent':
            item['opened_at'] = utc(page_visits[pid])
        item = apply_query(item, fields[pid], terms)
        if item is not None:
            items.append(item)
    for f, pid in files:
        if f.id not in selected_files:
            continue
        p = pages[pid]
        item = file_item(f, p, ws[p.workspace_id], roles[p.id])
        if category == 'recent':
            item['opened_at'] = utc(activity[f.id].opened_at)
        item = apply_query(item, [('title', f.original_name, {})], terms)
        if item is not None:
            items.append(item)
    for item in items:
        if item['kind'] == 'page' and item.get('parent_id') not in roles:
            item['parent_id'] = None
    sort_field = {'recent': 'opened_at', 'deleted': 'deleted_at'}.get(category, 'updated_at')
    items.sort(key=lambda i: (i[sort_field], str(i['id'])), reverse=True)
    return envelope(items, limit, offset)


async def file_access(db, file_id, user):
    f = await find(db, StoredFile, file_id)
    block = await find(db, Block, f.block_id)
    await page_access(db, block.page_id, user)
    return f


@router.post('/files/{file_id}/visit', status_code=204)
async def visit_file(file_id: UUID, db: Session, user: Actor):
    """Record opening uploaded-file metadata after a successful client open."""
    await file_access(db, file_id, user)
    await record_file_visit(db, file_id, user.id)
    return Response(status_code=204)


@router.put('/files/{file_id}/favorite', status_code=204)
async def favorite_file(file_id: UUID, db: Session, user: Actor):
    await file_access(db, file_id, user)
    await upsert_activity(db, FileActivity, {'file_id': file_id, 'user_id': user.id}, {'favorite': True})
    return Response(status_code=204)


@router.delete('/files/{file_id}/favorite', status_code=204)
async def unfavorite_file(file_id: UUID, db: Session, user: Actor):
    await file_access(db, file_id, user)
    await upsert_activity(db, FileActivity, {'file_id': file_id, 'user_id': user.id}, {'favorite': False})
    return Response(status_code=204)


@router.post('/pages/{page_id}/restore')
async def restore_page(page_id: UUID, db: Session, user: Actor):
    """Restore the deletion batch as one subtree; never restore a separate older deletion."""
    p = await find(db, Page, page_id)
    role = await page_role(db, p, user.id)
    if role is None:
        fail(404, 'Resource not found')
    if role == 'reader':
        fail(403, 'Insufficient permissions')
    await lock_workspace(db, p.workspace_id)
    await db.refresh(p)
    role = await page_role(db, p, user.id)
    if role not in ('owner', 'editor'):
        fail(404 if role is None else 403, 'Insufficient permissions')
    if p.deleted_at is None or p.deletion_batch_id is None:
        fail(409, 'Page is not in trash')
    if utc(p.deleted_at) < now() - timedelta(days=TRASH_DAYS):
        fail(404, 'Resource not found')
    batch = (await db.scalars(select(Page).where(Page.workspace_id == p.workspace_id,
        Page.deletion_batch_id == p.deletion_batch_id, Page.deleted_at.is_not(None)))).all()
    ids = {x.id for x in batch}
    roles, _ = await page_roles(db, user.id, p.workspace_id)
    if any(roles.get(i) not in ('owner', 'editor') for i in ids):
        fail(403, 'Insufficient permissions for subtree')
    roots = [x for x in batch if x.parent_id not in ids]
    if len(roots) != 1:
        fail(409, 'Invalid trash subtree')
    root = roots[0]
    if root.parent_id is not None:
        parent = await db.get(Page, root.parent_id)
        if parent is None or parent.deleted_at is not None:
            fail(409, 'Restore the parent page first')
        if await page_role(db, parent, user.id) not in ('owner', 'editor'):
            fail(403, 'Insufficient permissions for parent')
    await db.execute(update(Page).where(Page.workspace_id == p.workspace_id,
        Page.deletion_batch_id == p.deletion_batch_id).values(deleted_at=None,
        deletion_batch_id=None, updated_at=now()).execution_options(synchronize_session=False))
    await db.commit()
    return {'root_page_id': root.id, 'restored_page_ids': sorted(ids, key=str)}


@router.patch('/pages/{page_id}/privacy')
async def set_page_privacy(page_id: UUID, body: PagePrivacy, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'owner')
    p.is_private = body.is_private
    return await store(db, p)


@router.put('/pages/{page_id}/shares')
async def share_page(page_id: UUID, body: Invite, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'owner')
    target = await db.scalar(select(User).where(func.lower(User.email) == str(body.email).lower(), User.is_active.is_(True)))
    if target is None:
        fail(404, 'Active user not found')
    if target.id == user.id:
        fail(409, 'Owner already has access')
    await upsert_activity(db, PageGrant, {'page_id': p.id, 'user_id': target.id}, {'role': body.role})
    return {'page_id': p.id, 'user_id': target.id, 'role': body.role}


@router.get('/pages/{page_id}/shares')
async def list_page_shares(page_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user, 'owner')
    stmt = select(PageGrant, User).join(User, PageGrant.user_id == User.id).where(PageGrant.page_id == page_id)
    return [{**data(g), 'email': u.email, 'full_name': u.full_name} for g, u in (await db.execute(stmt)).all()]


@router.delete('/pages/{page_id}/shares/{user_id}', status_code=204)
async def revoke_page_share(page_id: UUID, user_id: UUID, db: Session, user: Actor):
    p = await page_access(db, page_id, user, 'owner')
    grant = await find(db, PageGrant, (page_id, user_id))
    await db.delete(grant)
    await db.flush()
    if await page_role(db, p, user_id) is None:
        await db.execute(delete(Favorite).where(Favorite.page_id == page_id, Favorite.user_id == user_id))
        await db.execute(delete(PageVisit).where(PageVisit.page_id == page_id, PageVisit.user_id == user_id))
        ids = select(StoredFile.id).join(Block, Block.id == StoredFile.block_id).where(Block.page_id == page_id)
        await db.execute(delete(FileActivity).where(FileActivity.user_id == user_id, FileActivity.file_id.in_(ids)))
    await db.commit()
    return Response(status_code=204)
