"""Reproducible, safe data for plan fixtures (С02–С13)."""
from pathlib import Path
from hashlib import sha256
from fastapi import UploadFile
from io import BytesIO

DATA = Path(__file__).with_name("plan_data")
MIMES = {
    "png":"image/png","jpeg":"image/jpeg","gif":"image/gif","webp":"image/webp","svg":"image/svg+xml",
    "pdf":"application/pdf","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx":"application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt":"text/plain","csv":"text/csv","json":"application/json","md":"text/markdown","html":"text/html",
    "zip":"application/zip","rar":"application/vnd.rar","mp3":"audio/mpeg","wav":"audio/wav","ogg":"audio/ogg",
    "flac":"audio/flac","mp4":"video/mp4","mov":"video/quicktime","webm":"video/webm",
}
DEFERRED = {"svg", "json", "html", "zip", "rar", "flac", "mov"}
SAMPLES = sorted(p.name for p in DATA.iterdir() if p.is_file() and p.name.startswith(("image.", "document.", "text.", "archive.", "audio.", "video.")))


def sample(name):
    return (DATA / name).read_bytes()


def checksum(data):
    return sha256(data).hexdigest()


def upload_object(name, data):
    return UploadFile(filename=name, file=BytesIO(data), size=len(data))
