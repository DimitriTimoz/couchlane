"""Receive large files in chunks, possibly in parallel and out of order."""

import os
import re
import shutil
import threading
import time

from . import archives, config, storage

MAX_CHUNK = 64 * 1024 * 1024
MAX_FILE = 256 * 1024 ** 3
MAX_CHUNKS = 200_000
SPARE_SPACE = 512 * 1024 ** 2
STALE_SECONDS = 6 * 3600


class Session:
    def __init__(self, upload_id, filename, folder, total_chunks, total_size):
        self.id = upload_id
        self.filename, self.folder = filename, folder
        self.total_chunks, self.total_size = total_chunks, total_size
        self.ranges = {}
        self.active = time.monotonic()
        self.busy = 0
        self.closed = False
        self.lock = threading.Lock()

    @property
    def directory(self):
        return os.path.join(config.UPLOAD_DIR, self.id)

    @property
    def part(self):
        return os.path.join(self.directory, "data.part")

    def matches(self, filename, folder, total_chunks, total_size):
        return (self.filename, self.folder, self.total_chunks, self.total_size) == (
            filename, folder, total_chunks, total_size)

    def is_complete(self):
        """Every byte must be covered. Counting chunks is not enough."""
        if len(self.ranges) < self.total_chunks:
            return False
        position = 0
        for start, length in sorted(self.ranges.values()):
            if start != position:
                return False
            position += length
        return position == self.total_size


_sessions = {}
_lock = threading.Lock()


def clean_id(value):
    value = str(value or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise storage.StorageError("Invalid upload identifier")
    return value


def _open(upload_id, filename, folder, total_chunks, total_size):
    with _lock:
        session = _sessions.get(upload_id)
        if session:
            if not session.matches(filename, folder, total_chunks, total_size):
                raise storage.StorageError("This upload identifier is already used", 409)
        else:
            full, _ = storage.resolve(folder)
            os.makedirs(full, exist_ok=True)
            os.makedirs(config.UPLOAD_DIR, exist_ok=True)
            pending = sum(s.total_size - sum(n for _, n in list(s.ranges.values()))
                          for s in _sessions.values())
            needed = total_size + SPARE_SPACE
            for place, extra in ((config.UPLOAD_DIR, pending), (full, 0)):
                if shutil.disk_usage(place).free < needed + extra:
                    raise storage.StorageError(
                        f"Not enough disk space for {storage.format_bytes(total_size)}", 507)
            session = Session(upload_id, filename, folder, total_chunks, total_size)
            shutil.rmtree(session.directory, ignore_errors=True)
            os.makedirs(session.directory)
            with open(session.part, "wb"):
                pass
            _sessions[upload_id] = session
        session.busy += 1
        session.active = time.monotonic()
        return session


def _close(session):
    with _lock:
        session.busy -= 1
        session.active = time.monotonic()


def _forget(session):
    with _lock:
        if _sessions.get(session.id) is session:
            del _sessions[session.id]
    shutil.rmtree(session.directory, ignore_errors=True)


def save_chunk(upload_id, filename, folder, index, total_chunks, total_size, offset, stream, length):
    """Store ``length`` bytes read from ``stream``. The last chunk returns the finished file."""
    upload_id = clean_id(upload_id)
    name = storage.safe_name(filename) or f"upload_{upload_id}.bin"
    if not 1 <= total_chunks <= MAX_CHUNKS or not 0 <= index < total_chunks:
        raise storage.StorageError("Invalid chunk number")
    if not 0 < total_size <= MAX_FILE:
        raise storage.StorageError("Invalid file size")
    if not 0 < length <= MAX_CHUNK or offset < 0 or offset + length > total_size:
        raise storage.StorageError("This chunk is outside of the file")
    session = _open(upload_id, name, folder, total_chunks, total_size)
    try:
        received = 0
        with open(session.part, "r+b") as f:
            f.seek(offset)
            while received < length:
                block = stream.read(min(1024 * 1024, length - received))
                if not block:
                    raise storage.StorageError("The connection was interrupted, send this chunk again")
                f.write(block)
                received += len(block)
        with session.lock:
            session.ranges[index] = (offset, length)
            complete = len(session.ranges) == total_chunks and not session.closed
            if complete and not session.is_complete():
                session.closed = True
                raise storage.StorageError("The received chunks do not match the file size, start again")
            session.closed = session.closed or complete
    except FileNotFoundError:
        raise storage.StorageError("This upload was cancelled", 410) from None
    finally:
        _close(session)
        if session.closed and not session.is_complete():
            _forget(session)
    if not complete:
        return {"status": "chunk_received", "chunk_index": index, "total_chunks": total_chunks}
    try:
        return _finish(session)
    finally:
        _forget(session)


def _finish(session):
    if os.path.getsize(session.part) != session.total_size:
        raise storage.StorageError("The uploaded file is incomplete, start again")
    folder, rel = storage.resolve(session.folder)
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, session.filename)
    if os.path.isdir(target):
        raise storage.StorageError("A folder with this name already exists", 409)
    try:
        os.replace(session.part, target)
    except OSError:
        # Different filesystem: copy next to the target first, so an existing file
        # is replaced only by a complete one.
        part = os.path.join(folder, f".{session.id}.kyber-part")
        try:
            shutil.copyfile(session.part, part)
            os.replace(part, target)
        finally:
            if os.path.exists(part):
                os.unlink(part)
    rel_path = f"{rel}/{session.filename}".lstrip("/")
    result = {
        "status": "completed", "filename": session.filename, "rel_path": rel_path,
        "size": session.total_size, "size_formatted": storage.format_bytes(session.total_size),
        "is_archive": storage.file_type(session.filename) == "archive",
    }
    storage.mirror_key(target)
    if result["is_archive"] and ("key" in rel_path.lower() or "firmware" in rel_path.lower()):
        try:
            archives.extract(rel_path)
            result["extracted"] = True
        except (storage.StorageError, OSError) as e:
            result["warning"] = f"The file was saved, but not extracted: {e}"
    return result


def cancel(upload_id):
    upload_id = clean_id(upload_id)
    with _lock:
        session = _sessions.pop(upload_id, None)
    if session:
        shutil.rmtree(session.directory, ignore_errors=True)
    return {"status": "ok"}


def clean_stale(max_age=STALE_SECONDS):
    """Drop abandoned uploads, including folders left by a previous run."""
    now = time.monotonic()
    with _lock:
        for session in list(_sessions.values()):
            if not session.busy and now - session.active > max_age:
                del _sessions[session.id]
        known = set(_sessions)
        try:
            leftovers = [e.path for e in os.scandir(config.UPLOAD_DIR) if e.name not in known]
        except OSError:
            return
        for path in leftovers:
            shutil.rmtree(path, ignore_errors=True)


def run_cleanup(interval=600):
    while True:
        try:
            clean_stale()
        except Exception as e:
            print(f"[uploads] Cleanup failed: {e}")
        time.sleep(interval)
