"""Screenshots of the stream in full quality, kept with the games."""

import os
import re
import threading
import time

from . import config, pictures
from .storage import StorageError

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}\.png")
MAX_LISTED = 500
_lock = threading.Lock()


def folder():
    return os.path.join(config.GAMES_DIR, "captures")


def path(name):
    """Full path of an existing capture."""
    full = os.path.join(folder(), name) if isinstance(name, str) and NAME.fullmatch(name) else ""
    if not full or os.path.islink(full) or not os.path.isfile(full):
        raise StorageError("This capture does not exist", 404)
    return full


def take(app=None):
    from .windows import Desktop
    if not _lock.acquire(timeout=5):
        raise StorageError("Another capture is being saved", 409)
    try:
        desktop = Desktop(config.DISPLAY)
        try:
            width = desktop.size()[0]
            data = pictures.png(*desktop.picture(width))
        finally:
            desktop.display.close()
        label = app if app and re.fullmatch(r"[A-Za-z0-9_.-]{1,140}", app) else "screen"
        base = f"{label.lstrip('_.-') or 'screen'}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
        name = f"{base}.png"
        for i in range(2, 100):
            if not os.path.exists(os.path.join(folder(), name)):
                break
            name = f"{base}_{i}.png"
        config.write_atomic(os.path.join(folder(), name), data, 0o644)
        return {"status": "ok", "name": name, "size": len(data)}
    finally:
        _lock.release()


def listing():
    found = []
    try:
        entries = list(os.scandir(folder()))
    except OSError:
        entries = []
    for entry in entries:
        if NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
            info = entry.stat(follow_symlinks=False)
            found.append({"name": entry.name, "size": info.st_size, "when": int(info.st_mtime),
                          "app": entry.name.rpartition("_")[0].rpartition("_")[0]})
    found.sort(key=lambda c: (c["when"], c["name"]), reverse=True)
    return {"status": "ok", "captures": found[:MAX_LISTED]}


def delete(name):
    os.unlink(path(name))
    return {"status": "ok"}
