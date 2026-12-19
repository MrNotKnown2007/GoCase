"""Opt-in real-size tests for Б-17-П / И-17-П (NOT a load test).

Run explicitly. Generates valid padded files of 50/100/500 MiB without storing
a huge bytes object or checking generated binaries into git. The HTTP upload
streams multipart through the real ASGI API; the response body isn't a large file.
Keep at least 3 GiB free in the Docker filesystem for temporary copies/spooling.
"""
import hashlib
import struct
import zlib

import httpx
import pytest
from fastapi import HTTPException, UploadFile

import file_storage as fs
from editor_models import StoredFile
from main import app
from plan_helpers import MIMES, sample
from test_api import call
from test_plan_integration import actors, spaces, tree, blocks, db_get
from uuid import UUID

CASES=[("image.png","image"),("text.txt","file"),("audio.wav","audio"),("video.mp4","video")]
REAL={"image":50*1024**2,"file":100*1024**2,"audio":500*1024**2,"video":500*1024**2}
CHUNK=1024**2


def zeros(f,n,byte=b"\0",crc=None):
    piece=byte*CHUNK
    while n:
        chunk=piece[:min(n,CHUNK)]
        f.write(chunk)
        if crc is not None:
            crc=zlib.crc32(chunk,crc)
        n-=len(chunk)
    return crc


def padded(path,name,size):
    raw=sample(name)
    with path.open("wb") as f:
        if name.endswith(".txt"):
            f.write(raw)
            zeros(f,size-len(raw),b"a")
        elif name.endswith(".png"):
            # Insert a valid private ancillary PNG chunk before IEND.
            assert raw[-8:-4]==b"IEND"
            kind=b"paDd"
            n=size-len(raw)-12
            f.write(raw[:-12])
            f.write(struct.pack(">I",n)+kind)
            crc=zeros(f,n,crc=zlib.crc32(kind))
            f.write(struct.pack(">I",crc & 0xffffffff))
            f.write(raw[-12:])
        elif name.endswith(".wav"):
            # Extend RIFF with a standard JUNK chunk; preserve the audio payload.
            assert raw[:4]==b"RIFF" and raw[8:12]==b"WAVE"
            n=size-len(raw)-8
            assert n%2==0
            f.write(raw[:4]+struct.pack("<I",size-8)+raw[8:])
            f.write(b"JUNK"+struct.pack("<I",n))
            zeros(f,n)
        else:
            assert raw[4:8]==b"ftyp"
            n=size-len(raw)
            f.write(raw)
            f.write(struct.pack(">I",n)+b"free")
            zeros(f,n-8)
    assert path.stat().st_size==size


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


@pytest.mark.parametrize("name,kind",CASES)
def test_B_17_P_real_size(tmp_path,monkeypatch,name,kind):
    size=REAL[kind]
    assert fs.LIMITS[kind]==size
    source=tmp_path/name
    storage=tmp_path/"storage"
    monkeypatch.setenv("FILE_STORAGE_DIR",str(storage))
    padded(source,name,size)
    try:
        # Unknown length forces actual streaming comparison, not a check of a fake size attribute.
        with source.open("rb") as f:
            key,original,mime,actual_kind,n=fs.save(UploadFile(f,filename=name,size=None))
        saved=fs.location(key)
        assert (original,mime,actual_kind,n)==(name,MIMES[name.split(".")[-1]],kind,size)
        assert saved.stat().st_size==size and digest(saved)==digest(source)
        fs.discard(key)
        with source.open("ab") as f:
            f.write(b"X")
        with source.open("rb") as f:
            with pytest.raises(HTTPException) as exc:
                fs.save(UploadFile(f,filename=name,size=None))
        assert exc.value.status_code==413
        assert not list(storage.iterdir())
    finally:
        source.unlink(missing_ok=True)


@pytest.mark.parametrize("name,kind",CASES)
def test_I_17_P_real_size_streaming(blocks,tmp_path,name,kind):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    size=REAL[kind]
    assert fs.LIMITS[kind]==size
    source=tmp_path/name
    padded(source,name,size)
    async def send():
        # httpx multipart sends data from file incrementally through ASGI.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://testserver",timeout=None) as ac:
            with source.open("rb") as f:
                return await ac.post(pp+"/files",headers={"Authorization":"Bearer "+o},
                                     files={"file":(name,f,MIMES[name.split(".")[-1]])})
    try:
        good=c.portal.call(send)
        assert good.status_code==201,good.text
        info=good.json()
        assert info["size_bytes"]==size and info["original_name"]==name
        stored=db_get(c,StoredFile,UUID(info["id"]))
        saved=fs.location(stored.storage_key)
        assert saved.stat().st_size==size and digest(saved)==digest(source)
        with source.open("ab") as f:
            f.write(b"X")
        bad=c.portal.call(send)
        assert bad.status_code==413,bad.text
        assert [x["id"] for x in call(c,"GET",pp+"/files",200,o)]==[info["id"]]
    finally:
        # Workspace deletion clears binary blobs from current content and versions.
        call(c,"DELETE",d["wp"],204,o)
        source.unlink(missing_ok=True)
