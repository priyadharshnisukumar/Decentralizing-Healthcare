"""Validated, encrypted file storage outside the public static folder."""
import os
import re
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
from werkzeug.utils import secure_filename

STORED_NAME_RE = re.compile(r"^[0-9a-f]{32}\.enc$")

# extension -> (mime type, check on the first bytes of the file)
_TYPES = {
    "pdf": ("application/pdf", lambda b: b.startswith(b"%PDF-")),
    "jpg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "jpeg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "png": ("image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
}


class UploadError(Exception):
    """A user-facing validation problem with an uploaded file."""


class DocumentMissing(Exception):
    pass


class DocumentCorrupt(Exception):
    pass


def make_fernet(key):
    return Fernet(key.encode() if isinstance(key, str) else key)


def _fernet():
    return current_app.extensions["fernet"]


def validate_upload(file):
    """Check an uploaded werkzeug FileStorage. Returns (data, mime, display_name)."""
    if file is None or not file.filename:
        raise UploadError("Please choose a file to upload.")

    name = file.filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in current_app.config["ALLOWED_EXTENSIONS"]:
        raise UploadError("Only PDF, JPG, JPEG and PNG files are allowed.")

    max_bytes = current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024
    data = file.stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UploadError(f"File is too large (maximum {current_app.config['MAX_UPLOAD_MB']} MB).")
    if not data:
        raise UploadError("The uploaded file is empty.")

    mime, looks_right = _TYPES[ext]
    if not looks_right(data):
        raise UploadError("The file content does not match its extension.")

    display = secure_filename(name)[:150] or f"document.{ext}"
    return data, mime, display


def _path_for(stored_filename):
    if not STORED_NAME_RE.fullmatch(stored_filename or ""):
        raise ValueError("invalid stored filename")
    base = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    path = (base / stored_filename).resolve()
    if path.parent != base:  # defence against path traversal
        raise ValueError("invalid stored filename")
    return path


def store_encrypted(data):
    """Encrypt bytes and write them under a random internal name. Returns that name."""
    stored_filename = uuid.uuid4().hex + ".enc"
    path = _path_for(stored_filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = _fernet().encrypt(data)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(token)
    return stored_filename


def read_decrypted(stored_filename):
    path = _path_for(stored_filename)
    try:
        token = path.read_bytes()
    except FileNotFoundError:
        raise DocumentMissing(stored_filename)
    try:
        return _fernet().decrypt(token)
    except InvalidToken:
        raise DocumentCorrupt(stored_filename)


def delete_stored(stored_filename):
    """Remove a file. Only used to clean up when saving the database row failed."""
    try:
        _path_for(stored_filename).unlink(missing_ok=True)
    except ValueError:
        pass
