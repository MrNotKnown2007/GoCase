"""Private, flat storage. Only server-generated keys can address files."""
import codecs
import logging
import os
import re
import zipfile
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image

MIB = 1024 * 1024
LIMITS = {'image': 50*MIB, 'file': 100*MIB, 'audio': 500*MIB, 'video': 500*MIB}
FORM_LIMIT = max(LIMITS.values()) + MIB
TYPES = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
    'webp': 'image/webp', 'gif': 'image/gif',
    'txt': 'text/plain', 'md': 'text/markdown', 'csv': 'text/csv',
    'pdf': 'application/pdf', 'mp3': 'audio/mpeg', 'wav': 'audio/wav',
    'ogg': 'audio/ogg', 'mp4': 'video/mp4', 'webm': 'video/webm',
}
OFFICE = {'docx': ('word/document.xml', 'wordprocessingml.document'),
          'xlsx': ('xl/workbook.xml', 'spreadsheetml.sheet'),
          'pptx': ('ppt/presentation.xml', 'presentationml.presentation')}
for ext, (_, subtype) in OFFICE.items():
    TYPES[ext] = 'application/vnd.openxmlformats-officedocument.' + subtype


def root():
    return Path(os.getenv('FILE_STORAGE_DIR') or Path(__file__).with_name('uploads'))


def location(key):
    if not re.fullmatch(r'[0-9a-f]{32}\.blob', key):
        return None
    return root() / key


def discard(key):
    path = location(key)
    if path:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.exception('Could not remove attachment %s', key)


def validate_content(path, ext, mime):
    with path.open('rb') as stream:
        head = stream.read(4096)
    if mime.startswith('image/'):
        with Image.open(path, formats=['JPEG', 'PNG', 'GIF', 'WEBP']) as img:
            if img.width * img.height > 50_000_000 or Image.MIME.get(img.format) != mime:
                return False
            img.verify()
        return True
    if ext in OFFICE:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            return ('[Content_Types].xml' in names and OFFICE[ext][0] in names
                    and not any(n.lower().endswith('vbaproject.bin') for n in names))
    if mime.startswith('text/'):
        decoder = codecs.getincrementaldecoder('utf-8')()
        with path.open('rb') as stream:
            while chunk := stream.read(MIB):
                if b'\x00' in chunk:
                    return False
                decoder.decode(chunk)
            decoder.decode(b'', final=True)
        return True
    if ext == 'pdf':
        return head.startswith(b'%PDF-')
    if ext == 'mp3':
        return head.startswith(b'ID3') or (len(head) >= 4 and head[0] == 255 and head[1] & 0xE6 == 0xE2)
    if ext == 'wav':
        return head.startswith(b'RIFF') and head[8:12] == b'WAVE'
    if ext == 'ogg':
        return head.startswith(b'OggS') and (b'vorbis' in head or b'OpusHead' in head)
    if ext == 'webm':
        return head.startswith(b'\x1aE\xdf\xa3') and b'webm' in head
    return ext == 'mp4' and head[4:8] == b'ftyp' and len(head) >= 16


def save(upload):
    name = (upload.filename or '').strip()
    if not name or len(name) > 255 or re.search(r'[/\\:\x00-\x1f\x7f]', name):
        raise HTTPException(422, 'Invalid filename')
    ext = Path(name).suffix[1:].lower()
    mime = TYPES.get(ext)
    if not mime:
        raise HTTPException(415, 'Unsupported file extension')
    kind = mime.split('/')[0]
    if kind not in LIMITS:
        kind = 'file'
    if upload.size and upload.size > LIMITS[kind]:
        raise HTTPException(413, 'File too large')
    key = uuid4().hex + '.blob'
    path = location(key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    total = 0
    with path.open('xb') as out:
        try:
            while chunk := upload.file.read(MIB):
                total += len(chunk)
                if total > LIMITS[kind]:
                    raise HTTPException(413, 'File too large')
                out.write(chunk)
            out.close()
            if not total:
                raise HTTPException(422, 'Empty file')
            try:
                valid = validate_content(path, ext, mime)
            except (OSError, ValueError, SyntaxError, zipfile.BadZipFile, Image.DecompressionBombError):
                valid = False
            if not valid:
                raise HTTPException(415, 'File content does not match extension')
        except BaseException:
            out.close()
            discard(key)
            raise
    return key, name, mime, kind, total
