"""Page duplication and immutable version history."""
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlalchemy import delete, select

from editor_api import Actor, Session, access, fail, page_access, lock_workspace, visible_page_data
from editor_models import Block, Page, PageVersion, now
from editor_schemas import DuplicatePage
from file_storage import discard, location
from page_acl import page_role, private_pages
from page_history import (ensure_baseline, materialize_snapshot, public_snapshot,
                          record_version, snapshot_page, version_metadata)

router = APIRouter(tags=['versions'])


@router.post('/pages/{page_id}/duplicate', status_code=201)
async def duplicate_page(page_id: UUID, db: Session, user: Actor, body: DuplicatePage | None = None):
    source = await page_access(db, page_id, user, 'editor')
    _, role = await access(db, source.workspace_id, user, 'editor')
    private = private_pages(source.workspace_id)
    if role != 'owner' and await db.scalar(select(private.c.id).where(private.c.id == source.id)) is not None:
        fail(403, 'Only the owner can duplicate a private branch')
    if source.parent_id is not None:
        await page_access(db, source.parent_id, user, 'editor')
    snapshot = await snapshot_page(db, source)
    snapshot['title'] = body.title if body and body.title else source.title[:192] + ' (копия)'
    copied = Page(workspace_id=source.workspace_id, parent_id=source.parent_id,
                  title=snapshot['title'], is_private=source.is_private)
    db.add(copied)
    keys = []
    try:
        await db.flush()
        await materialize_snapshot(db, copied, snapshot, user.id, keys)
        await record_version(db, copied, user.id, 'duplicate')
        await db.commit()
    except Exception:
        for key in keys:
            discard(key)
        raise
    return await visible_page_data(db, copied, user)


async def get_version(db, page_id, version_id):
    v = await db.get(PageVersion, version_id)
    if v is None or v.page_id != page_id:
        fail(404, 'Version not found')
    return v


@router.get('/pages/{page_id}/versions')
async def list_versions(page_id: UUID, db: Session, user: Actor,
                        limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    page = await page_access(db, page_id, user)
    # Lazy baseline for pages that predate 0008. Recheck access after lock.
    await lock_workspace(db, page.workspace_id)
    await db.refresh(page)
    if page.deleted_at is not None or await page_role(db, page, user.id) is None:
        fail(404, 'Resource not found')
    await ensure_baseline(db, page)
    versions = (await db.scalars(select(PageVersion).where(PageVersion.page_id == page.id)
                                 .order_by(PageVersion.number.desc()).offset(offset).limit(limit))).all()
    result = [version_metadata(v) for v in versions]
    await db.commit()
    return result


@router.get('/pages/{page_id}/versions/{version_id}')
async def read_version(page_id: UUID, version_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user)
    v = await get_version(db, page_id, version_id)
    return {**version_metadata(v), 'snapshot': public_snapshot(v)}


@router.get('/pages/{page_id}/versions/{version_id}/files/{file_id}/content', response_class=FileResponse)
async def version_file(page_id: UUID, version_id: UUID, file_id: UUID, db: Session, user: Actor,
                       download: bool = False):
    await page_access(db, page_id, user)
    v = await get_version(db, page_id, version_id)
    for b in v.snapshot['blocks']:
        f = b.get('file')
        if f and f['id'] == str(file_id):
            path = location(f['storage_key'])
            if path and not path.is_symlink() and path.is_file():
                inline = not download and f['mime_type'].startswith(('image/', 'audio/', 'video/'))
                return FileResponse(path, filename=f['original_name'], media_type=f['mime_type'],
                                    content_disposition_type='inline' if inline else 'attachment',
                                    headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
    fail(404, 'File content not found')


@router.post('/pages/{page_id}/versions/{version_id}/restore')
async def restore_version(page_id: UUID, version_id: UUID, db: Session, user: Actor):
    page = await page_access(db, page_id, user, 'editor')
    version = await get_version(db, page_id, version_id)
    await ensure_baseline(db, page)
    keys = []
    try:
        # Preserve current state even for documents created before history was enabled.
        await record_version(db, page, user.id, 'before_restore')
        await db.execute(delete(Block).where(Block.page_id == page.id))
        await materialize_snapshot(db, page, version.snapshot, user.id, keys)
        page.updated_at = now()
        restored = await record_version(db, page, user.id, 'restore', force=True)
        await db.commit()
    except Exception:
        for key in keys:
            discard(key)
        raise
    return {'page': await visible_page_data(db, page, user), 'version': version_metadata(restored)}
