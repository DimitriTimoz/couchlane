"""Screenshots and videos of the games in full quality, kept with the games."""

import os
import re
import threading
import time

from . import config, moments, pictures
from .storage import StorageError

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}\.(?:png|mp4)")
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


def poster(name):
    """The picture that stands for a video in a list."""
    return os.path.join(folder(), ".posters", f"{name}.jpg")


def new_path(app, extension):
    # What is taken in a moment belongs to its game.
    try:
        app = moments.source(app) if app else app
    except moments.MomentError:
        pass
    label = app if app and re.fullmatch(r"[A-Za-z0-9_.-]{1,140}", app) else "screen"
    base = f"{label.lstrip('_.-') or 'screen'}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
    os.makedirs(folder(), exist_ok=True)
    found = os.path.join(folder(), f"{base}.{extension}")
    for i in range(2, 100):
        if not os.path.exists(found):
            break
        found = os.path.join(folder(), f"{base}_{i}.{extension}")
    return found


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
        target = new_path(app, "png")
        config.write_atomic(target, data, 0o644)
        return {"status": "ok", "name": os.path.basename(target), "size": len(data)}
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
                          "video": entry.name.endswith(".mp4"),
                          "app": entry.name.rpartition("_")[0].rpartition("_")[0]})
    found.sort(key=lambda c: (c["when"], c["name"]), reverse=True)
    return {"status": "ok", "captures": found[:MAX_LISTED]}


def delete(name):
    os.unlink(path(name))
    try:
        os.unlink(poster(name))
    except OSError:
        pass
    return {"status": "ok"}
