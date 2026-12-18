"""Transactional content snapshots and deep copying. Call while holding workspace lock."""
from copy import deepcopy
from shutil import copyfileobj
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from editor_models import (Block, PageTable, TableColumn, TableRow, TableCell,
                           StoredFile, PageVersion, VersionFile, now)
from file_storage import location, discard


async def ordered(db, model, fk, value):
    return (await db.scalars(select(model).where(fk == value)
                             .order_by(model.position, model.id))).all()


async def snapshot_page(db, page):
    """JSON with a stable order and no ORM objects/timestamps of mutable children."""
    await db.flush()
    blocks = await ordered(db, Block, Block.page_id, page.id)
    block_ids = [b.id for b in blocks]
    tables = {t.block_id: t for t in (await db.scalars(
        select(PageTable).where(PageTable.block_id.in_(block_ids)))).all()}
    files = {f.block_id: f for f in (await db.scalars(
        select(StoredFile).where(StoredFile.block_id.in_(block_ids)))).all()}
    result = {'title': page.title, 'content': page.content, 'blocks': []}
    for b in blocks:
        item = {'id': str(b.id), 'type': b.type, 'position': b.position,
                'content': deepcopy(b.content)}
        if t := tables.get(b.id):
            cols = await ordered(db, TableColumn, TableColumn.table_id, t.id)
            rows = await ordered(db, TableRow, TableRow.table_id, t.id)
            cells = (await db.scalars(select(TableCell).where(TableCell.table_id == t.id)
                                      .order_by(TableCell.row_id, TableCell.column_id))).all()
            values = {r.id: {} for r in rows}
            for c in cells:
                values[c.row_id][str(c.column_id)] = c.value
            item['table'] = {
                'id': str(t.id), 'name': t.name, 'appearance': deepcopy(t.appearance),
                'columns': [{'id': str(c.id), 'name': c.name, 'type': c.type,
                             'options': deepcopy(c.options), 'position': c.position} for c in cols],
                'rows': [{'id': str(r.id), 'position': r.position, 'cells': values[r.id]} for r in rows],
            }
        if f := files.get(b.id):
            item['file'] = {'id': str(f.id), 'original_name': f.original_name,
                            'mime_type': f.mime_type, 'size_bytes': f.size_bytes,
                            'storage_key': f.storage_key}
        result['blocks'].append(item)
    return result


async def latest(db, page_id):
    return await db.scalar(select(PageVersion).where(PageVersion.page_id == page_id)
                           .order_by(PageVersion.number.desc()).limit(1))


async def record_version(db, page, author_id, action, *, force=False):
    """Record successful state in the same DB transaction as the edit."""
    snapshot = await snapshot_page(db, page)
    previous = await latest(db, page.id)
    if previous is not None and snapshot == previous.snapshot and not force:
        return previous
    v = PageVersion(page_id=page.id, number=1 if previous is None else previous.number+1,
                    author_id=author_id, action=action, snapshot=snapshot)
    db.add(v)
    await db.flush()
    for b in snapshot['blocks']:
        if f := b.get('file'):
            db.add(VersionFile(version_id=v.id, file_id=UUID(f['id']), storage_key=f['storage_key']))
    await db.flush()
    return v


async def ensure_baseline(db, page):
    """Existing documents receive their first version before the first change/read."""
    return await latest(db, page.id) or await record_version(db, page, None, 'baseline')


async def save_content(db, page, user, action='edit'):
    page.updated_at = now()
    v = await record_version(db, page, user.id, action)
    await db.commit()
    return v


def version_metadata(v):
    return {'id': v.id, 'page_id': v.page_id, 'number': v.number,
            'author_id': v.author_id, 'created_at': v.created_at, 'action': v.action}


def public_snapshot(v):
    snapshot = deepcopy(v.snapshot)
    for b in snapshot['blocks']:
        if f := b.get('file'):
            f.pop('storage_key')
            f['url'] = f'/pages/{v.page_id}/versions/{v.id}/files/{f["id"]}/content'
            b['content'].update(file_id=f['id'], name=f['original_name'], url=f['url'])
    return snapshot


def copy_binary(source, expected_size):
    src = location(source)
    try:
        if not src or src.is_symlink() or not src.is_file() or src.stat().st_size != expected_size:
            raise HTTPException(409, 'Attachment content is unavailable')
    except OSError as exc:
        raise HTTPException(409, 'Attachment content is unavailable') from exc
    key = uuid4().hex + '.blob'
    dest = location(key)
    try:
        # Files are immutable; use an independent physical blob for a new file.
        with src.open('rb') as inp, dest.open('xb') as out:
            copyfileobj(inp, out, length=1024**2)
    except OSError as exc:
        discard(key)
        raise HTTPException(507, 'File storage unavailable') from exc
    return key


async def materialize_snapshot(db, page, snapshot, user_id, created_keys):
    """Create new IDs for every content entity. Caller commits or discards copied blobs."""
    page.title = snapshot['title']
    page.content = snapshot['content']
    for item in snapshot['blocks']:
        b = Block(page_id=page.id, type=item['type'], position=item['position'],
                  content=deepcopy(item['content']))
        db.add(b)
        await db.flush()
        if t := item.get('table'):
            table = PageTable(block_id=b.id, name=t['name'], appearance=deepcopy(t['appearance']))
            db.add(table)
            await db.flush()
            cols = {}
            for c in t['columns']:
                col = TableColumn(table_id=table.id, name=c['name'], type=c['type'],
                                  options=deepcopy(c['options']), position=c['position'])
                db.add(col)
                cols[c['id']] = col
            rows = []
            for r in t['rows']:
                row = TableRow(table_id=table.id, position=r['position'])
                db.add(row)
                rows.append((r, row))
            await db.flush()
            for r, row in rows:
                for cid, value in r['cells'].items():
                    db.add(TableCell(table_id=table.id, row_id=row.id,
                                     column_id=cols[cid].id, value=value))
        if f := item.get('file'):
            key = await run_in_threadpool(copy_binary, f['storage_key'], f['size_bytes'])
            created_keys.append(key)
            fid = uuid4()
            b.content = {**b.content, 'file_id': str(fid), 'name': f['original_name'],
                         'url': f'/files/{fid}/content'}
            db.add(StoredFile(id=fid, block_id=b.id, uploaded_by=user_id, storage_key=key,
                              original_name=f['original_name'], mime_type=f['mime_type'],
                              size_bytes=f['size_bytes']))
    await db.flush()
