"""Extract archives next to themselves, without trusting their content."""

import os
import shutil
import stat
import subprocess
import tempfile

from . import config, storage

MIN_FREE = 1024 ** 3


def seven_zip():
    return shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")


def listed_size(tool, archive, options=()):
    res = subprocess.run([tool, "l", "-slt", "-p", *options, archive], capture_output=True, text=True,
                         errors="replace", timeout=120)
    if res.returncode != 0:
        raise storage.StorageError("This archive is damaged or protected by a password")
    return sum(int(line[7:]) for line in res.stdout.splitlines()
               if line.startswith("Size = ") and line[7:].isdigit())


def _extract(tool, archive, target):
    # -snl- is not supported everywhere, so links are rejected afterwards instead.
    res = subprocess.run([tool, "x", "-y", "-p", f"-o{target}", archive],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    if res.returncode != 0:
        detail = " ".join(res.stderr.split())[-200:]
        raise storage.StorageError(f"Extraction failed: {detail or 'unknown error'}")


def _check_tree(root):
    """Everything must be a plain file or folder that stays in ``root``."""
    for folder, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(folder, name)
            mode = os.lstat(path).st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise storage.StorageError(f"The archive contains a link or special file: {name}")
            os.chmod(path, 0o755 if stat.S_ISDIR(mode) else 0o644)


def merge(src, dst, written):
    """Move everything from ``src`` into ``dst``, over the files with the same names."""
    for entry in list(os.scandir(src)):
        target = os.path.join(dst, entry.name)
        if entry.is_dir(follow_symlinks=False):
            if os.path.islink(target) or (os.path.lexists(target) and not os.path.isdir(target)):
                raise storage.StorageError(f"{entry.name} already exists and is not a folder", 409)
            os.makedirs(target, exist_ok=True)
            merge(entry.path, target, written)
        else:
            if os.path.isdir(target) and not os.path.islink(target):
                raise storage.StorageError(f"{entry.name} already exists and is a folder", 409)
            os.replace(entry.path, target)
            written.append(target)


def install_switch_files(paths):
    """Put Switch keys and firmware where the emulators look for them."""
    for path in paths:
        name = path.lower()
        if name.endswith(".keys"):
            storage.mirror_key(path)
        elif name.endswith(".nca") and "firmware" in name:
            target = os.path.join(config.FIRMWARE_DIR, os.path.basename(path))
            if not os.path.exists(target) or os.path.getsize(target) != os.path.getsize(path):
                os.makedirs(config.FIRMWARE_DIR, exist_ok=True)
                part = target + ".kyber-part"
                shutil.copyfile(path, part)
                os.replace(part, target)


def extract(path, delete_archive=False):
    full, rel = storage.resolve_existing(path)
    if not os.path.isfile(full):
        raise storage.StorageError("This is not an archive")
    if storage.file_type(full) != "archive" and not full.lower().endswith(".iso"):
        raise storage.StorageError("This archive format is not supported")
    tool = seven_zip()
    if not tool:
        raise storage.StorageError("7-Zip is not installed on the server", 500)
    folder = os.path.dirname(full)
    needed = listed_size(tool, full)
    if shutil.disk_usage(folder).free < needed + MIN_FREE:
        raise storage.StorageError(
            f"Not enough disk space, {storage.format_bytes(needed)} are needed", 507)
    work = tempfile.mkdtemp(prefix=".kyber-extract-", dir=folder)
    try:
        _extract(tool, full, work)
        # .tar.gz and friends hold a single tar file: unpack that one too.
        content = os.listdir(work)
        if len(content) == 1 and content[0].lower().endswith(".tar") and not full.lower().endswith(".zip"):
            inner = os.path.join(work, content[0])
            _check_tree(work)
            unpacked = os.path.join(work, "content")
            _extract(tool, inner, unpacked)
            os.unlink(inner)
            source = unpacked
        else:
            source = work
        _check_tree(source)
        written = []
        merge(source, folder, written)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    install_switch_files(written)
    if delete_archive and full not in written:
        os.unlink(full)
    name = os.path.basename(full)
    return {"status": "ok", "message": f"Extracted {name}", "archive": name,
            "files": len(written), "target_dir": os.path.dirname(rel)}
