"""Browse and manage the ROM and BIOS folders."""

import os
import re
import shutil
import stat

from . import config

EXTENSIONS = {
    "rom": {".nsp", ".xci", ".nsz", ".xcz", ".nup", ".iso", ".chd", ".cso", ".rvz", ".wbfs", ".gcm", ".cue", ".bin",
            ".3ds", ".cia", ".nds", ".gba", ".gbc", ".gb", ".sfc", ".smc", ".nes", ".n64", ".z64", ".v64",
            ".elf", ".dol", ".pbp", ".md", ".gen", ".smd"},
    "key": {".keys"},
    "archive": {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz"},
    "save": {".sav", ".srm", ".state"},
    "binary": {".dat", ".img", ".nca"},
    "executable": {".exe", ".msi", ".sh", ".appimage"},
}


# The folder of the downloads has a name that no ROM folder has.
DOWNLOADS = "@downloads"


def downloads():
    return os.path.join(config.GAMES_DIR, "downloads")


class StorageError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def format_bytes(size):
    size = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def inside(base, path):
    base, path = os.path.realpath(base), os.path.realpath(path)
    return path == base or path.startswith(base.rstrip("/") + "/")


def resolve(path):
    """Turn a client path into (absolute path, clean relative path).

    ROMs are at the root, BIOS files below ``bios/`` and downloads below ``@downloads/``. Raises StorageError when the
    path leaves these folders, directly or through a symbolic link."""
    if path is None:
        raise StorageError("A path is required")
    raw = str(path).replace("\\", "/").strip()
    if "\x00" in raw:
        raise StorageError("Invalid path")
    roms, bios = os.path.abspath(config.ROMS_DIR), os.path.abspath(config.BIOS_DIR)
    for base, prefix in ((bios, "bios"), (roms, "")):
        if raw == base or raw.startswith(base + "/"):
            raw = f"{prefix}/{raw[len(base):]}"
            break
    parts = [p for p in raw.split("/") if p and p != "."]
    if any(set(p) == {"."} for p in parts):
        raise StorageError("Invalid path")
    if parts and parts[0] == "roms":
        parts = parts[1:]
    if parts and parts[0] == "bios":
        base, inner = bios, parts[1:]
    elif parts and parts[0] == DOWNLOADS:
        base, inner = os.path.abspath(downloads()), parts[1:]
    else:
        base, inner = roms, parts
    full = os.path.join(base, *inner)
    # The parent is checked, so a broken or outside link can still be deleted by name.
    if not inside(base, os.path.dirname(full) if inner else full):
        raise StorageError("Access denied", 403)
    return full, "/".join(parts)


def resolve_existing(path):
    full, rel = resolve(path)
    base = {"bios": config.BIOS_DIR, DOWNLOADS: downloads()}.get(rel.split("/")[0], config.ROMS_DIR)
    if not os.path.exists(full) or not inside(base, full):
        raise StorageError("Not found", 404)
    return full, rel


def safe_name(name):
    """Keep letters from any language, spaces and common punctuation."""
    name = os.path.basename(str(name).replace("\\", "/")).strip()
    name = re.sub(r"[^\w\-.()\[\] '&+,!#@~=]", "_", name).strip()
    name = name.encode("utf-8")[:240].decode("utf-8", "ignore")
    return "" if not name or set(name) == {"."} else name.lstrip(".") or ""


def file_type(name):
    ext = os.path.splitext(name)[1].lower()
    return next((kind for kind, exts in EXTENSIONS.items() if ext in exts), "file")


def browse(path=""):
    full, rel = resolve_existing(path or "")
    if not os.path.isdir(full):
        raise StorageError("This is not a folder")
    parts = rel.split("/") if rel else []
    folders, files, total = [], [], 0
    with os.scandir(full) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            item_path = "/".join(parts + [entry.name])
            try:
                info = entry.stat()
                if entry.is_dir():
                    count = size = 0
                    with os.scandir(entry.path) as children:
                        for child in children:
                            if not child.name.startswith("."):
                                count += 1
                                size += child.stat().st_size if child.is_file() else 0
                    folders.append({"name": entry.name, "path": item_path, "item_count": count,
                                    "size_formatted": format_bytes(size), "modified": int(info.st_mtime)})
                else:
                    total += info.st_size
                    files.append({"name": entry.name, "path": item_path, "size": info.st_size,
                                  "size_formatted": format_bytes(info.st_size),
                                  "extension": os.path.splitext(entry.name)[1].lower(),
                                  "type": file_type(entry.name), "modified": int(info.st_mtime)})
            except OSError:
                # A broken link or an unreadable folder is still shown, so it can be deleted.
                files.append({"name": entry.name, "path": item_path, "size": 0, "size_formatted": "unreadable",
                              "extension": "", "type": "file", "modified": 0})
    folders.sort(key=lambda x: x["name"].lower())
    files.sort(key=lambda x: x["name"].lower())
    try:
        free = shutil.disk_usage(full).free
    except OSError:
        free = 0
    return {
        "status": "ok",
        "current_path": rel,
        "parent_path": "/".join(parts[:-1]) if parts else None,
        "breadcrumbs": [{"name": "ROMs", "path": ""}] + [
            {"name": p, "path": "/".join(parts[:i + 1])} for i, p in enumerate(parts)],
        "folders": folders,
        "files": files,
        "total_folders": len(folders),
        "total_files": len(files),
        "total_size": format_bytes(total),
        "free_bytes": free,
        "free_formatted": format_bytes(free),
    }


def create_folder(path, name):
    full, rel = resolve_existing(path or "")
    if not isinstance(name, str) or ".." in name or "/" in name or not safe_name(name):
        raise StorageError("Invalid folder name")
    clean = safe_name(name)
    target = os.path.join(full, clean)
    if os.path.lexists(target) and not os.path.isdir(target):
        raise StorageError("A file with this name already exists", 409)
    os.makedirs(target, exist_ok=True)
    return {"status": "ok", "folder_name": clean, "path": f"{rel}/{clean}".lstrip("/")}


def delete(path):
    if path is None or not str(path).strip():
        raise StorageError("A path is required")
    full, rel = resolve(path)
    if rel in ("", "bios", DOWNLOADS):
        raise StorageError("This folder cannot be deleted", 403)
    if not os.path.lexists(full):
        raise StorageError("Not found", 404)
    if os.path.islink(full) or not os.path.isdir(full):
        remove_mirrored_key(full)
        os.unlink(full)
    else:
        os.chmod(full, os.stat(full).st_mode | stat.S_IRWXU)
        for root, dirs, _ in os.walk(full):
            for d in dirs:
                child = os.path.join(root, d)
                if not os.path.islink(child):
                    os.chmod(child, os.stat(child).st_mode | stat.S_IRWXU)
        shutil.rmtree(full)
    return {"status": "ok", "deleted": rel}


def mirror_key(path):
    """Emulators read keys from their own folders."""
    name = os.path.basename(path)
    if not name.lower().endswith(".keys"):
        return
    for folder in config.KEY_DIRS:
        target = os.path.join(folder, name)
        os.makedirs(folder, exist_ok=True)
        if os.path.lexists(target):
            os.unlink(target)
        os.symlink(path, target)


def remove_mirrored_key(path):
    name = os.path.basename(path)
    if not name.lower().endswith(".keys"):
        return
    for folder in config.KEY_DIRS:
        target = os.path.join(folder, name)
        if os.path.islink(target) and os.readlink(target) == path:
            os.unlink(target)


