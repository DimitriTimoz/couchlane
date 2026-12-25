"""Move data into the /games volume without ever losing a file."""

import filecmp
import os
import shutil

PENDING_SUFFIX = ".pending-migration"
CONFLICTS_DIR = "migration-conflicts"


def _copy_verified(src, dst):
    """Copy across filesystems, and only expose a complete file."""
    tmp = dst + ".kyber-part"
    try:
        shutil.copy2(src, tmp)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise OSError(f"incomplete copy of {src}")
        st = os.stat(src)
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
        except PermissionError:
            pass
        os.replace(tmp, dst)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


def _move_file(src, dst):
    if os.path.islink(src):
        os.symlink(os.readlink(src), dst)
        os.unlink(src)
        return
    try:
        os.rename(src, dst)
    except OSError:
        _copy_verified(src, dst)
        os.unlink(src)


def _same(a, b):
    if os.path.islink(a) or os.path.islink(b):
        return os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
    return os.path.isfile(a) and os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def _free_name(path):
    candidate, n = path, 1
    while os.path.lexists(candidate):
        candidate, n = f"{path}.{n}", n + 1
    return candidate


def merge_tree(src, dst, conflicts):
    """Move every file of ``src`` into ``dst``. Existing files in ``dst`` win, and the
    other version is kept in ``conflicts``. Returns the errors; what failed stays in ``src``."""
    errors = []
    for root, dirs, files in os.walk(src, topdown=True):
        rel = os.path.relpath(root, src)
        links = [d for d in dirs if os.path.islink(os.path.join(root, d))]
        dirs[:] = [d for d in dirs if d not in links]
        target_root = os.path.normpath(os.path.join(dst, rel))
        for d in list(dirs):
            target = os.path.join(target_root, d)
            try:
                if os.path.lexists(target) and not os.path.isdir(target):
                    raise OSError(f"{target} exists and is not a directory")
                if not os.path.isdir(target):
                    os.makedirs(target)
                    shutil.copystat(os.path.join(root, d), target)
                    st = os.stat(os.path.join(root, d))
                    try:
                        os.chown(target, st.st_uid, st.st_gid)
                    except PermissionError:
                        pass
            except OSError as e:
                errors.append(str(e))
                dirs.remove(d)
        for name in files + links:
            source = os.path.join(root, name)
            target = os.path.join(target_root, name)
            try:
                if not os.path.lexists(target):
                    _move_file(source, target)
                elif _same(source, target):
                    os.unlink(source)
                else:
                    kept = _free_name(os.path.normpath(os.path.join(conflicts, rel, name)))
                    os.makedirs(os.path.dirname(kept), exist_ok=True)
                    _move_file(source, kept)
            except OSError as e:
                errors.append(f"{source}: {e}")
    # Only empty directories are removed.
    for root, _, _ in os.walk(src, topdown=False):
        try:
            os.rmdir(root)
        except OSError:
            pass
    return errors


def migrate_and_link(src, dst, games_dir):
    """Replace the directory ``src`` with a link to ``dst`` after moving its content."""
    os.makedirs(dst, exist_ok=True)
    os.makedirs(os.path.dirname(src), exist_ok=True)
    pending = src + PENDING_SUFFIX
    conflicts = os.path.join(games_dir, CONFLICTS_DIR, src.strip("/").replace("/", "_"))
    if os.path.isdir(src) and not os.path.islink(src):
        if os.path.realpath(src) == os.path.realpath(dst) or os.path.ismount(src):
            print(f"[setup] {src} is a mounted directory, leaving it in place.")
            return False
        if os.path.lexists(pending):
            # A previous migration was interrupted: put its remaining files aside too.
            merge_tree(pending, dst, conflicts)
        if os.path.lexists(pending):
            pending = _free_name(pending)
        os.rename(src, pending)
    if os.path.isdir(pending):
        print(f"[setup] Moving {src} to {dst}...")
        errors = merge_tree(pending, dst, conflicts)
        if errors:
            print(f"[setup] WARNING: {len(errors)} item(s) could not be moved. "
                  f"They are safe in {pending} and will be retried on the next start.")
            for e in errors[:10]:
                print(f"[setup]   {e}")
        if os.path.isdir(conflicts):
            print(f"[setup] Files that differ from existing ones were kept in {conflicts}.")
    link(dst, src)
    return True


def link(target, path):
    """Point ``path`` at ``target``. Never touches a real file or directory."""
    if os.path.islink(path):
        if os.readlink(path) == target:
            return
        os.unlink(path)
    elif os.path.lexists(path):
        print(f"[setup] {path} already exists and is not a link, leaving it in place.")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(target, path)
