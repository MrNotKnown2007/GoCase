"""Authenticated binary attachment endpoints."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, UploadFile, HTTPException
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from editor_api import (Actor, Session, data, delete_block, fail, find, next_position,
                        page_access)
from editor_models import Block, StoredFile, now
from page_history import ensure_baseline, save_content
from file_storage import FORM_LIMIT, discard, location, save
from search_api import file_access
from search_core import record_file_visit


class LimitedFormRoute(APIRoute):
    """Reject oversized requests before multipart spooling, including chunked uploads."""
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limited(request: Request):
            if request.method != 'POST':
                return await handler(request)
            size = request.headers.get('content-length')
            if size and (not size.isdecimal() or len(size) > 12 or int(size) > FORM_LIMIT):
                fail(413, 'Request too large')
            receive = request.receive
            total = 0

            async def bounded():
                nonlocal total
                message = await receive()
                total += len(message.get('body', b''))
                if total > FORM_LIMIT:
                    raise HTTPException(413, 'Request too large')
                return message
            return await handler(Request(request.scope, bounded))
        return limited


router = APIRouter(tags=['files'], route_class=LimitedFormRoute)


def metadata(f):
    return {'id': f.id, 'block_id': f.block_id, 'original_name': f.original_name,
            'mime_type': f.mime_type, 'size_bytes': f.size_bytes, 'created_at': f.created_at,
            'url': f'/files/{f.id}/content'}


@router.post('/pages/{page_id}/files', status_code=201)
async def upload_file(page_id: UUID, file: UploadFile, db: Session, user: Actor):
    await page_access(db, page_id, user, 'editor')
    await db.commit()  # release the workspace lock during copying
    try:
        key, name, mime, kind, size = await run_in_threadpool(save, file)
    except OSError:
        fail(507, 'File storage unavailable')
    try:
        page = await page_access(db, page_id, user, 'editor')
        await ensure_baseline(db, page)
        fid = uuid4()
        block = Block(page_id=page_id, type=kind,
                      position=await next_position(db, Block, Block.page_id, page_id),
                      content={'file_id': str(fid), 'name': name, 'url': f'/files/{fid}/content'})
        db.add(block)
        await db.flush()
        f = StoredFile(id=fid, block_id=block.id, uploaded_by=user.id, original_name=name,
                       storage_key=key, mime_type=mime, size_bytes=size)
        db.add(f)
        await save_content(db, page, user, 'upload')
    except Exception:
        discard(key)
        raise
    return {**metadata(f), 'block': {**data(block), 'table_id': None}}


@router.get('/pages/{page_id}/files')
async def list_files(page_id: UUID, db: Session, user: Actor):
    await page_access(db, page_id, user)
    files = await db.scalars(select(StoredFile).join(Block, Block.id == StoredFile.block_id)
                             .where(Block.page_id == page_id).order_by(Block.position, Block.id))
    return [metadata(f) for f in files]


@router.get('/files/{file_id}')
async def get_file(file_id: UUID, db: Session, user: Actor):
    return metadata(await file_access(db, file_id, user))


@router.get('/files/{file_id}/content', response_class=FileResponse)
async def content(file_id: UUID, db: Session, user: Actor, download: bool = False):
    f = await file_access(db, file_id, user)
    path = location(f.storage_key)
    if not path or path.is_symlink() or not path.is_file():
        fail(404, 'File content not found')
    inline = not download and f.mime_type.startswith(('image/', 'audio/', 'video/'))
    await record_file_visit(db, f.id, user.id)
    return FileResponse(path, media_type=f.mime_type, filename=f.original_name,
                        content_disposition_type='inline' if inline else 'attachment',
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store'})


@router.delete('/files/{file_id}', status_code=204)
async def delete_file(file_id: UUID, db: Session, user: Actor):
    f = await find(db, StoredFile, file_id)
    return await delete_block(f.block_id, db, user)
