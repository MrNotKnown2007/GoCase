"""One access policy for page reads/writes, search and personal collections."""
from sqlalchemy import select, case, and_, or_
from editor_models import Page, PageGrant, Workspace, Membership


def private_pages(workspace_id=None):
    """Private pages and descendants, including trash, with cycle-safe UNION."""
    seed = select(Page.id).where(Page.is_private.is_(True))
    if workspace_id is not None:
        seed = seed.where(Page.workspace_id == workspace_id)
    tree = seed.cte('private_tree', recursive=True)
    return tree.union(select(Page.id).join(tree, Page.parent_id == tree.c.id))


def role_query(user_id, workspace_id=None, page_id=None):
    private = private_pages(workspace_id)
    inherited = and_(Membership.accepted.is_(True), ~Page.id.in_(select(private.c.id)))
    role = case(
        (Workspace.owner_id == user_id, 'owner'),
        (or_(PageGrant.role == 'editor', and_(inherited, Membership.role == 'editor')), 'editor'),
        (or_(PageGrant.role == 'reader', and_(inherited, Membership.role == 'reader')), 'reader'),
        else_=None,
    )
    stmt = select(Page.id, Page.workspace_id, role.label('role')).join(
        Workspace, Workspace.id == Page.workspace_id).outerjoin(Membership, and_(
        Membership.workspace_id == Page.workspace_id, Membership.user_id == user_id)).outerjoin(
        PageGrant, and_(PageGrant.page_id == Page.id, PageGrant.user_id == user_id))
    if workspace_id is not None:
        stmt = stmt.where(Page.workspace_id == workspace_id)
    if page_id is not None:
        stmt = stmt.where(Page.id == page_id)
    return stmt.where(role.is_not(None))


async def page_role(db, page, user_id):
    row = (await db.execute(role_query(user_id, page.workspace_id, page.id))).first()
    return row.role if row is not None else None


async def page_roles(db, user_id, workspace_id=None):
    rows = (await db.execute(role_query(user_id, workspace_id))).all()
    return {r.id: r.role for r in rows}, {r.workspace_id for r in rows}
