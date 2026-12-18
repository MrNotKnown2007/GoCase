"""Page Markdown and table CSV exchange."""
import csv
import io
import re
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import APIRouter, Response, UploadFile
from sqlalchemy import select

from editor_api import (Actor, Session, fail, next_position, ordered, page_access,
                        table_access, table_data)
from editor_models import Block, PageTable, TableCell, TableColumn, TableRow, now
from page_history import ensure_baseline, save_content
from files_api import LimitedFormRoute

router = APIRouter(tags=['export'], route_class=LimitedFormRoute)


def attachment(text, mime, filename):
    return Response(text, media_type=mime, headers={
        'Content-Disposition': f'attachment; filename="{filename}"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


def matrix(table):
    yield [c['name'] for c in table['columns']]
    for row in table['rows']:
        yield [row['cells'].get(str(c['id']), '') for c in table['columns']]


def plain(text):
    return re.sub(r'([\\`*_{}\[\]<>#!|~])', r'\\\1', str(text))


def markdown_table(table):
    rows = list(matrix(table))
    lines = ['## ' + plain(table['name'])]
    if rows[0]:
        rows.insert(1, ['---'] * len(rows[0]))
        lines.append('')
        for row in rows:
            lines.append('| ' + ' | '.join(plain(v).replace('\n', '<br>') for v in row) + ' |')
    return '\n'.join(lines)


def markdown_block(b):
    c = b.content
    raw = str(c.get('text') or c.get('name') or c.get('title') or '')
    text = plain(raw)
    if b.type == 'code':
        code = str(c.get('code', raw))
        fence = '`' * max([3] + [len(m)+1 for m in re.findall(r'`+', code)])
        return f'{fence}\n{code}\n{fence}'
    if b.type == 'heading':
        return '## ' + text
    if b.type == 'divider':
        return '---'
    if b.type in ('list', 'quote'):
        lines = c.get('items')
        lines = map(plain, lines) if isinstance(lines, list) else text.splitlines()
        return '\n'.join(('- ' if b.type == 'list' else '> ') + line for line in lines)
    if b.type in ('file', 'image', 'video', 'audio', 'link', 'bookmark', 'subpage'):
        url = str(c.get('url') or '')
        try:
            valid = urlsplit(url).scheme in ('http', 'https') or url.startswith('/files/')
        except ValueError:
            valid = False
        if valid:
            dest = quote(url, safe=':/?&=%+#@,;')
            return ('!' if b.type == 'image' else '') + f'[{text or b.type}]({dest})'
        return text or plain(url)
    return text


@router.get('/pages/{page_id}/export', response_class=Response)
async def export_page(page_id: UUID, db: Session, user: Actor):
    page = await page_access(db, page_id, user)
    parts = ['# ' + plain(page.title), plain(page.content)]
    for block in await ordered(db, Block, Block.page_id, page_id):
        if block.type == 'table':
            t = await db.scalar(select(PageTable).where(PageTable.block_id == block.id))
            if t:
                parts.append(markdown_table(await table_data(db, t)))
        else:
            parts.append(markdown_block(block))
    return attachment('\n\n'.join(filter(None, parts)) + '\n', 'text/markdown', f'page-{page_id}.md')


def spreadsheet_value(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


@router.get('/tables/{table_id}/export', response_class=Response)
async def export_table(table_id: UUID, db: Session, user: Actor):
    t, _ = await table_access(db, table_id, user)
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    for row in matrix(await table_data(db, t)):
        writer.writerow(map(spreadsheet_value, row))
    return attachment('\ufeff' + out.getvalue(), 'text/csv', f'table-{table_id}.csv')


def parse_csv(raw):
    if len(raw) > 5 * 1024**2:
        fail(413, 'CSV exceeds 5 MiB')
    try:
        stream = io.StringIO(raw.decode('utf-8-sig'), newline='')
        reader = csv.reader(stream, strict=True)
        headers = [v.strip() for v in next(reader)]
        if not 1 <= len(headers) <= 100 or any(not v or len(v) > 200 or '\0' in v for v in headers):
            fail(422, 'Invalid CSV headers')
        rows = []
        for row in reader:
            if len(rows) >= 200 or len(row) != len(headers) or any('\0' in v for v in row):
                fail(422, 'Invalid CSV row or more than 200 rows')
            rows.append(row)
        return headers, rows
    except (UnicodeError, StopIteration, csv.Error):
        fail(422, 'Expected a UTF-8 CSV with a header row')


@router.post('/pages/{page_id}/tables/import', status_code=201)
async def import_table(page_id: UUID, file: UploadFile, db: Session, user: Actor):
    page = await page_access(db, page_id, user, 'editor')
    if not (file.filename or '').lower().endswith('.csv'):
        fail(415, 'Expected .csv')
    headers, values = parse_csv(await file.read(5 * 1024**2 + 1))
    await ensure_baseline(db, page)
    block = Block(page_id=page_id, type='table', content={},
                  position=await next_position(db, Block, Block.page_id, page_id))
    db.add(block)
    await db.flush()
    table = PageTable(block_id=block.id, name='CSV')
    db.add(table)
    await db.flush()
    cols = [TableColumn(table_id=table.id, position=i, name=v, type='text', options=[])
            for i, v in enumerate(headers)]
    rows = [TableRow(table_id=table.id, position=i) for i in range(len(values))]
    db.add_all(cols + rows)
    await db.flush()
    db.add_all([TableCell(table_id=table.id, row_id=row.id, column_id=col.id, value=value)
                for row, fields in zip(rows, values) for col, value in zip(cols, fields) if value])
    await save_content(db, page, user, 'import')
    return await table_data(db, table)
