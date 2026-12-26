"""Games that come from no store: downloaded, uploaded, or already in a folder of the server.

Each one has a folder in ``/games/added``:
    game.json   what is known about it
    files/      the content of its archive. A game may also stay in another folder of /games
    prefix/     the Windows it runs in, for a Windows game
    cover.*     its picture, when the user chose one
Everything is written next to its final place and moved there when it is complete. Windows
programs run with umu, which downloads Proton the first time.
"""

import contextlib
import http.client
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import archives, config, programs, storage
from .storage import StorageError

UMU = "/usr/local/bin/umu-run"
PREFIX = "own-"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
COVERS = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}
MAX_COVER = 12 * 1024 * 1024
PARTIAL = (".crdownload", ".part", ".kyber-part", ".tmp")
# Folders of /games that belong to something else.
TAKEN = {"added", "downloads", "steam", "heroic", "roms", "bios", "saves", "retroarch", "captures", "moments", "lost+found"}
OTHER_VOLUME = re.compile(r"\.part0*([2-9]|[1-9]\d+)\.rar$|\.[rz]\d\d$|\.(7z|zip)\.(?!0*1$)\d+$|-\d+\.bin$", re.I)
ATTEMPTS = 6
_lock = threading.RLock()


class Cancelled(Exception):
    pass


def folder():
    return os.path.join(config.GAMES_DIR, "added")


def downloads():
    return storage.downloads()


# --- Records ------------------------------------------------------------------

def _home(game_id):
    slug = game_id[len(PREFIX):] if isinstance(game_id, str) and game_id.startswith(PREFIX) else ""
    if not SLUG.fullmatch(slug):
        raise StorageError("Unknown game", 404)
    return os.path.join(folder(), slug)


def read(game_id):
    data = config.read_json(os.path.join(_home(game_id), "game.json"))
    if not isinstance(data, dict) or not isinstance(data.get("name"), str):
        raise StorageError("Unknown game", 404)
    return {"program": None, "setup": None, "arguments": "", "folder": None, "size": 0, **data}


def _write(game_id, data):
    config.write_json(os.path.join(_home(game_id), "game.json"), data)


def files_of(game_id, data):
    """The folder with the files of a game."""
    outside = data.get("folder")
    if not outside:
        return os.path.join(_home(game_id), "files")
    path = os.path.join(config.GAMES_DIR, str(outside))
    if os.path.dirname(os.path.realpath(path)) != os.path.realpath(config.GAMES_DIR):
        raise StorageError("The folder of this game is outside of the games folder", 403)
    return path


def _roots(game_id, data):
    return {"files": files_of(game_id, data), "windows": os.path.join(_home(game_id), "prefix/drive_c"),
            "downloads": downloads()}


def locate(game_id, data, reference):
    """The path of ``files:bin/game``. A game can be moved with its folder, so no full path is kept."""
    place, _, inner = str(reference or "").partition(":")
    root = _roots(game_id, data).get(place)
    path = os.path.join(root, inner) if root and inner else ""
    if not path or not os.path.isfile(path) or not storage.inside(root, path):
        raise StorageError("This program is no longer there", 404)
    return path


def _slug(name):
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60].strip("-")
    return text or "game-" + uuid.uuid5(uuid.NAMESPACE_URL, name).hex[:12]


def clean_name(name):
    name = " ".join(str(name or "").split())
    if not name or len(name) > 120 or any(unicodedata.category(c) == "Cc" for c in name):
        raise StorageError("Choose a name of 1 to 120 characters")
    return name


def scan(watched):
    """Yield (information, command, cover) of every game that is ready."""
    root = folder()
    watched.add(root)
    try:
        slugs = sorted(name for name in os.listdir(root) if SLUG.fullmatch(name))
    except OSError:
        return
    for slug in slugs:
        game_id, home = PREFIX + slug, os.path.join(root, slug)
        watched.update((home, os.path.join(home, "game.json")))
        try:
            data = read(game_id)
        except StorageError:
            continue
        cover = next((path for path in (os.path.join(home, "cover" + e) for e in COVERS.values()) if os.path.isfile(path)), None)
        start = data["setup"] or data["program"]
        yield {
            "id": game_id, "store": "own", "name": data["name"], "size": int(data["size"] or 0), "last_played": 0, "seconds": 0,
            "installed": bool(start), "progress": None, "cover": bool(cover), "hero": False, "launcher": None,
            "setup": bool(data["setup"]),
        }, ["/usr/local/bin/couchlane", "run-added", game_id], cover


# --- Jobs -----------------------------------------------------------------------

class Job:
    """Something that takes a while: a download or an installation."""

    def __init__(self, action, name, game=None):
        self.id, self.action, self.name, self.game = uuid.uuid4().hex[:12], action, name, game
        self.step, self.progress, self.error, self.done = "Waiting", 0, None, False
        self.finished = 0.0
        self.stop = threading.Event()

    def info(self):
        return {"id": self.id, "action": self.action, "name": self.name, "game": self.game, "step": self.step,
                "progress": self.progress, "error": self.error, "done": self.done}

    def report(self, step, progress):
        if self.stop.is_set():
            raise Cancelled
        self.step, self.progress = step, max(0, min(100, int(progress)))

    def run(self, task):
        try:
            task(self)
        except Cancelled:
            self.forget()
        except StorageError as e:
            self.error = str(e)
        except Exception as e:
            print(f"[added] {self.action} {self.name}: {type(e).__name__}: {e}")
            self.error = f"It failed: {e}"
        self.finished, self.done = time.monotonic(), True

    def forget(self):
        with _lock:
            _jobs.pop(self.id, None)


_jobs = {}


def _start(job, task):
    with _lock:
        _jobs[job.id] = job
    threading.Thread(target=job.run, args=(task,), daemon=True, name=f"added-{job.action}").start()
    return job.info()


def jobs():
    with _lock:
        # A failure is shown until it was read. A success is visible in the library.
        for job in list(_jobs.values()):
            if job.done and not job.error and time.monotonic() - job.finished > 30:
                job.forget()
        return [job.info() for job in _jobs.values()]


def _busy(game_id):
    return any(j.game == game_id and not j.done for j in list(_jobs.values()))


def cancel(job_id):
    job = _jobs.get(job_id)
    if job:
        job.stop.set()
        if job.done:
            job.forget()
    return {"status": "ok"}


def installing():
    """{game: (name, progress)} of what is being installed."""
    with _lock:
        return {j.game: (j.name, j.progress) for j in _jobs.values() if j.game and not j.done}


# --- Downloads -------------------------------------------------------------------

def _installable(name):
    lower = name.lower()
    return lower.endswith((*programs.ARCHIVES, ".7z.001", ".zip.001", ".exe", ".msi", ".sh", ".run", ".appimage", ".x86_64")) \
        and not OTHER_VOLUME.search(lower)


def listing():
    found = []
    with contextlib.suppress(OSError), os.scandir(downloads()) as entries:
        for entry in entries:
            if entry.name.startswith(".") or not entry.is_file(follow_symlinks=False):
                continue
            info = entry.stat()
            partial = entry.name.lower().endswith(PARTIAL)
            found.append({"name": entry.name, "size": info.st_size, "when": int(info.st_mtime), "partial": partial,
                          "installable": not partial and _installable(entry.name), "title": programs.title(entry.name)})
    found.sort(key=lambda f: -f["when"])
    return {"downloads": found, "jobs": jobs(), "windows": os.path.exists(UMU)}


def _download_path(name):
    if not isinstance(name, str) or not name or name != os.path.basename(name) or name.startswith("."):
        raise StorageError("Not found", 404)
    path = os.path.join(downloads(), name)
    if not os.path.isfile(path) or os.path.islink(path):
        raise StorageError("Not found", 404)
    return path


def delete_download(name):
    os.unlink(_download_path(name))
    return {"status": "ok"}


def _filename(response):
    name = response.headers.get_filename()
    if not name:
        name = urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(response.geturl()).path))
    return storage.safe_name(name) or "download"


def _request(url, start=0, tag=None):
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Accept-Encoding": "identity"}
    if start:
        headers["Range"] = f"bytes={start}-"
        if tag:
            headers["If-Range"] = tag
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30)
    except urllib.error.HTTPError as e:
        raise StorageError(f"The site refused this link: {e.code} {e.reason}") from None
    if urllib.parse.urlsplit(response.geturl()).scheme not in ("http", "https"):
        response.close()
        raise StorageError("This link cannot be downloaded")
    return response


def download(url):
    url = str(url or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
        valid = parts.scheme in ("http", "https") and parts.hostname and not re.search(r"[\s\x00-\x1f]", url)
    except ValueError:
        valid = False
    if not valid:
        raise StorageError("A link starts with https:// or http://")
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~-._")
    return _start(Job("download", parts.hostname), lambda job: _fetch(job, url))


def _free_name(name):
    """Never replace a file that is already there."""
    stem, extension = os.path.splitext(name)
    if stem.lower().endswith(".tar"):
        stem, extension = stem[:-4], stem[-4:] + extension
    path, number = os.path.join(downloads(), name), 1
    while os.path.lexists(path):
        number += 1
        path = os.path.join(downloads(), f"{stem} ({number}){extension}")
    return path


def _fetch(job, url):
    os.makedirs(downloads(), exist_ok=True)
    part = os.path.join(downloads(), f".{job.id}.kyber-part")
    received, total, tag, name, failures = 0, None, None, None, 0
    try:
        with open(part, "wb") as f:
            while True:
                try:
                    with _request(url, received, tag) as response:
                        if received and response.status != 206:
                            # The site cannot continue: start again.
                            received = 0
                            f.seek(0)
                            f.truncate()
                        if name is None:
                            if response.headers.get_content_type() == "text/html" and not response.headers.get_filename():
                                raise StorageError("This link opens a page and not a file. Open it in the browser of the "
                                                   "server, and download the game from there")
                            name = job.name = _filename(response)
                        length = response.headers.get("Content-Length", "")
                        total = received + int(length) if length.isdigit() else None
                        etag = response.headers.get("ETag", "")
                        tag = etag if etag and not etag.startswith("W/") else response.headers.get("Last-Modified")
                        if total and shutil.disk_usage(downloads()).free < total - received + archives.MIN_FREE:
                            raise StorageError(f"Not enough disk space, {storage.format_bytes(total)} are needed", 507)
                        while block := response.read(1024 * 1024):
                            f.write(block)
                            received += len(block)
                            failures = 0
                            job.report(f"Downloading, {storage.format_bytes(received)}", 100 * received / total if total else 0)
                            if not total and shutil.disk_usage(downloads()).free < archives.MIN_FREE:
                                raise StorageError("The disk is full", 507)
                    if total is None or received >= total:
                        break
                    raise ConnectionError("the connection was interrupted")
                except (OSError, http.client.HTTPException) as e:
                    failures += 1
                    if failures >= ATTEMPTS:
                        raise StorageError(f"The download failed: {getattr(e, 'reason', None) or e}") from None
                    if job.stop.wait(2 ** failures / 2):
                        raise Cancelled from None
        if not received:
            raise StorageError("This link gives an empty file")
        with _lock:
            target = _free_name(name)
            os.replace(part, target)
        job.name = os.path.basename(target)
        job.report("Downloaded", 100)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


# --- Installation ------------------------------------------------------------------

def _check_space(path):
    if shutil.disk_usage(path).free < archives.MIN_FREE:
        raise StorageError("The disk is full", 507)


def _unpack_tar(job, path, target):
    size = max(1, os.path.getsize(path))
    try:
        with open(path, "rb") as raw, tarfile.open(fileobj=raw) as archive:
            for number, member in enumerate(archive):
                if number % 50 == 0:
                    job.report("Extracting", 90 * raw.tell() / size)
                    _check_space(target)
                # The filter refuses everything that would leave the folder.
                archive.extract(member, target, filter="data")
    except tarfile.FilterError as e:
        raise StorageError(f"The archive contains a file that is not allowed: {e}") from None
    except (tarfile.TarError, EOFError, OSError) as e:
        raise StorageError(f"Extraction failed: {e}") from None


def _unpack_7z(job, path, target, options=()):
    tool = archives.seven_zip()
    if not tool:
        raise StorageError("7-Zip is not installed on the server", 500)
    needed = archives.listed_size(tool, path, options)
    if shutil.disk_usage(target).free < needed + archives.MIN_FREE:
        raise StorageError(f"Not enough disk space, {storage.format_bytes(needed)} are needed", 507)
    child = subprocess.Popen([tool, "x", "-y", "-p", "-bsp1", "-bso0", *options, f"-o{target}", path],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    errors = []
    reader = threading.Thread(target=lambda: errors.append(child.stderr.read()), daemon=True)
    reader.start()
    try:
        while data := child.stdout.read1(4096):
            found = re.findall(rb"(\d+)%", data)
            if found:
                job.report("Extracting", 90 * int(found[-1]) / 100)
        code = child.wait()
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        reader.join(5)
        child.stdout.close()
        child.stderr.close()
    if code:
        detail = " ".join(b"".join(errors).decode("utf-8", "replace").split())[-200:]
        raise StorageError(f"Extraction failed: {detail or 'unknown error'}")


def _tidy(root):
    """Links stay inside, programs can be started, and nothing special is left."""
    for place, folders, names in os.walk(root):
        for name in folders + names:
            path = os.path.join(place, name)
            if os.path.islink(path):
                if not storage.inside(root, path):
                    os.unlink(path)
            elif os.path.isdir(path):
                os.chmod(path, 0o755)
            elif not os.path.isfile(path):
                raise StorageError(f"The archive contains a special file: {name}")
            else:
                with open(path, "rb") as f:
                    head = f.read(4)
                os.chmod(path, 0o755 if head == b"\x7fELF" or head[:2] == b"#!" else 0o644)


def _content(root):
    """The folder with the game itself: archives often have a single folder around everything."""
    for _ in range(4):
        entries = [e for e in os.scandir(root) if e.name not in ("__MACOSX", ".DS_Store")]
        if len(entries) != 1 or not entries[0].is_dir(follow_symlinks=False) or entries[0].name.lower().endswith(".app"):
            break
        root = entries[0].path
    return root


def _is_bundle(path):
    """An installer for Linux made with makeself, which is a script followed by an archive."""
    with open(path, "rb") as f:
        return b"makeself" in f.read(65536).lower()


def _unpack(job, path, target):
    lower = path.lower()
    if lower.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        _unpack_tar(job, path, target)
    elif lower.endswith((".sh", ".run")) and _is_bundle(path):
        try:
            _unpack_7z(job, path, target, ("-tzip",))
        except StorageError as e:
            raise StorageError("This installer for Linux is not supported. Use an archive, or the version for Windows") from e
    elif lower.endswith((".exe", ".sh", ".run", ".appimage", ".x86_64")):
        job.report("Copying", 40)
        shutil.copyfile(path, os.path.join(target, os.path.basename(path)))
    else:
        _unpack_7z(job, path, target)
    _tidy(target)


def _size(root):
    total = 0
    for place, _, names in os.walk(root):
        for name in names:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(place, name)).st_size
    return total


def _choose(game_id, data):
    """Choose what to start, unless the choice of the user is still there."""
    with contextlib.suppress(StorageError):
        if data["program"] and locate(game_id, data, data["program"]):
            return
    root = files_of(game_id, data)
    found = programs.find(root, data["name"])
    ready = [p for p in found if not p["installer"] and p["likely"]]
    if ready and ready[0]["kind"] == "windows" and programs.is_installer(os.path.join(root, ready[0]["path"])):
        ready, found = [], [{**ready[0], "installer": True}, *found]
    setups = [p for p in found if p["installer"]]
    data["program"] = f"files:{ready[0]['path']}" if ready else None
    data["setup"] = f"files:{setups[0]['path']}" if setups and not ready else None


def _needs_windows(data):
    return str(data["setup"] or data["program"] or "").lower().endswith((".exe", ".msi"))


def install(name, title, update=None):
    """Install a downloaded file as a new game, or over ``update``, the identifier of one."""
    path = _download_path(name)
    if not _installable(name):
        raise StorageError("This file cannot be installed")
    title = clean_name(title) if update is None else read(update)["name"]
    game_id = update or PREFIX + _slug(title)
    with _lock:
        if _busy(game_id):
            raise StorageError(f"{title} is already being installed", 409)
        if not update and os.path.lexists(_home(game_id)):
            raise StorageError(f"{title} is already in the library", 409)
        # An installer often needs the files next to it, so it stays in the downloads.
        setup = name.lower().endswith((".exe", ".msi")) and programs.is_installer(path)
        return _start(Job("install", title, game_id), lambda job: _install(job, path, setup, bool(update)))


def _install(job, path, setup, update):
    home = _home(job.game)
    work = os.path.join(folder(), f".new-{job.id}")
    os.makedirs(os.path.join(work, "files"))
    try:
        if not setup:
            job.report("Extracting", 0)
            _unpack(job, path, os.path.join(work, "files"))
        if update:
            data = read(job.game)
            if setup:
                data["setup"] = f"downloads:{os.path.basename(path)}"
            else:
                target = files_of(job.game, data)
                os.makedirs(target, exist_ok=True)
                # Saves and settings next to the game stay.
                archives.merge(_content(os.path.join(work, "files")), target, [])
        else:
            data = {"name": job.name, "program": None, "setup": None, "arguments": "", "folder": None, "size": 0,
                    "added": int(time.time())}
            if setup:
                data["setup"] = f"downloads:{os.path.basename(path)}"
            content = _content(os.path.join(work, "files"))
            if content != os.path.join(work, "files"):
                os.rename(content, os.path.join(work, "content"))
                shutil.rmtree(os.path.join(work, "files"))
                os.rename(os.path.join(work, "content"), os.path.join(work, "files"))
            config.write_json(os.path.join(work, "game.json"), data)
            if job.stop.is_set():
                raise Cancelled
            os.rename(work, home)
        try:
            if not setup:
                _choose(job.game, data)
                data["size"] = _size(files_of(job.game, data))
            if not data["program"] and not data["setup"]:
                raise StorageError("There is no program for Linux or Windows in this file")
            if _needs_windows(data):
                prepare_windows(job, home)
            _write(job.game, data)
        except BaseException:
            if not update:
                shutil.rmtree(home, ignore_errors=True)
            raise
        job.report("Installed", 100)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def folders():
    """Folders of /games that hold a game nobody added yet."""
    used, found = set(), []
    for game in scan(set()):
        with contextlib.suppress(StorageError):
            used.add(read(game[0]["id"])["folder"])
    with os.scandir(config.GAMES_DIR) as entries:
        for entry in entries:
            if entry.name.startswith(".") or entry.name.lower() in TAKEN or entry.name in used \
                    or not entry.is_dir(follow_symlinks=False):
                continue
            if any(p["likely"] for p in programs.find(entry.path, entry.name)):
                found.append({"name": entry.name, "title": programs.title(entry.name)})
    return {"folders": sorted(found, key=lambda f: f["name"].lower())}


def adopt(name, title):
    """Add a game that stays where it is."""
    if name not in {f["name"] for f in folders()["folders"]}:
        raise StorageError("Unknown folder", 404)
    title = clean_name(title)
    game_id = PREFIX + _slug(title)
    with _lock:
        if os.path.lexists(_home(game_id)) or _busy(game_id):
            raise StorageError(f"{title} is already in the library", 409)
        return _start(Job("install", title, game_id), lambda job: _adopt(job, name))


def _adopt(job, name):
    home = _home(job.game)
    data = {"name": job.name, "program": None, "setup": None, "arguments": "", "folder": name, "size": 0,
            "added": int(time.time())}
    os.makedirs(home)
    try:
        job.report("Reading the folder", 10)
        _choose(job.game, data)
        data["size"] = _size(files_of(job.game, data))
        if _needs_windows(data):
            prepare_windows(job, home)
        _write(job.game, data)
    except BaseException:
        shutil.rmtree(home, ignore_errors=True)
        raise
    job.report("Installed", 100)


def clean():
    """Remove what an interrupted installation or download left."""
    for place in (folder(), downloads()):
        with contextlib.suppress(OSError):
            for entry in list(os.scandir(place)):
                if entry.name.startswith(".new-"):
                    shutil.rmtree(entry.path, ignore_errors=True)
                elif entry.name.startswith(".") and entry.name.endswith(".kyber-part"):
                    os.unlink(entry.path)
                elif place == folder() and SLUG.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False) \
                        and not os.path.exists(os.path.join(entry.path, "game.json")) \
                        and not os.path.exists(os.path.join(entry.path, "files")):
                    shutil.rmtree(entry.path, ignore_errors=True)


# --- Changes ------------------------------------------------------------------------

def details(game_id):
    data = read(game_id)
    roots, found = _roots(game_id, data), []
    for place in ("files", "windows"):
        found += [{**p, "path": f"{place}:{p['path']}"} for p in programs.find(roots[place], data["name"], place == "windows")]
    found.sort(key=lambda p: (p["installer"], not p["likely"]))
    return {"id": game_id, "name": data["name"], "program": data["program"], "setup": data["setup"],
            "arguments": data["arguments"], "folder": data["folder"], "programs": found[:60]}


def change(game_id, values):
    with _lock:
        data = read(game_id)
        if _busy(game_id):
            raise StorageError(f"{data['name']} is being installed", 409)
        if values.get("name") is not None:
            data["name"] = clean_name(values["name"])
        if values.get("arguments") is not None:
            text = str(values["arguments"]).strip()
            try:
                shlex.split(text)
            except ValueError:
                raise StorageError("A quote is missing in these options") from None
            if len(text) > 1000 or "\x00" in text:
                raise StorageError("These options are too long")
            data["arguments"] = text
        for key in ("program", "setup"):
            if values.get(key) is not None:
                if not programs.kind(locate(game_id, data, values[key])):
                    raise StorageError("This is not a program")
                data[key] = values[key]
                if key == "program":
                    data["setup"] = None
        if values.get("setup") == "":
            data["setup"] = None
        _write(game_id, data)
    return details(game_id)


def set_cover(game_id, name):
    """Use an uploaded picture, which leaves the downloads."""
    read(game_id)
    path = _download_path(name)
    try:
        if os.path.getsize(path) > MAX_COVER:
            raise StorageError("This picture is too large", 413)
        with open(path, "rb") as f:
            data = f.read()
        extension = next((e for magic, e in COVERS.items() if data.startswith(magic)), None)
        if not extension or (extension == ".webp" and data[8:12] != b"WEBP"):
            raise StorageError("Use a PNG, JPEG or WebP picture")
    finally:
        os.unlink(path)
    home = _home(game_id)
    config.write_atomic(os.path.join(home, "cover" + extension), data)
    for other in set(COVERS.values()) - {extension}:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(os.path.join(home, "cover" + other))
    return {"status": "ok"}


def remove(game_id):
    """Delete a game. The files of a folder that was only added stay where they are."""
    with _lock:
        read(game_id)
        if _busy(game_id):
            raise StorageError("This game is being installed", 409)
        gone = os.path.join(folder(), f".new-{uuid.uuid4().hex[:12]}")
        os.rename(_home(game_id), gone)
    shutil.rmtree(gone, ignore_errors=True)
    return {"status": "ok"}


# --- Windows ---------------------------------------------------------------------------

def windows_environment(home):
    return {
        "HOME": config.HOME, "GAMEID": "umu-default", "WINEPREFIX": os.path.join(home, "prefix"),
        # Proton takes 2 GB, so it is stored with the games.
        "UMU_FOLDERS_PATH": os.path.join(folder(), ".tools"),
        "PRESSURE_VESSEL_FILESYSTEMS_RW": config.GAMES_DIR,
    }


def prepare_windows(job, home):
    """Download Proton when it is missing, and create the Windows of one game."""
    if os.path.isdir(os.path.join(home, "prefix/drive_c/windows/system32")):
        return
    if not os.path.exists(UMU):
        raise StorageError("This server cannot run Windows programs")
    first = not os.path.isdir(os.path.join(folder(), ".tools/umu"))
    step = "Preparing Windows support. This happens once and downloads about 1 GB" if first else "Preparing Windows"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AUTH_PASSWORD", "LD_LIBRARY_PATH")}
    env.update(windows_environment(home), DISPLAY=config.DISPLAY, XAUTHORITY=config.XAUTHORITY)
    with subprocess.Popen([UMU, "createprefix"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as child:
        tail = []

        def collect():
            for line in child.stdout:
                tail.append(line.decode("utf-8", "replace").strip())
                del tail[:-20]
        threading.Thread(target=collect, daemon=True).start()
        try:
            end = time.monotonic() + 3600
            while child.poll() is None and time.monotonic() < end:
                job.report(step, 92)
                time.sleep(0.5)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
    if not os.path.isdir(os.path.join(home, "prefix/drive_c/windows/system32")):
        print("[added] Windows support failed:\n" + "\n".join(tail))
        raise StorageError("Windows support could not be prepared. Check the connection of the server to the internet")


# --- Start -------------------------------------------------------------------------------

def is_setup(game_id):
    """Whether the next start runs an installer."""
    try:
        return bool(read(game_id)["setup"])
    except StorageError:
        return False


def _finish_setup(game_id):
    """After an installer, find what it installed."""
    data = read(game_id)
    root = _roots(game_id, data)["windows"]
    found = [p for p in programs.find(root, data["name"], windows=True) if p["likely"] and not p["installer"]]
    setup, known = data["setup"], None
    with contextlib.suppress(StorageError):
        known = data["program"] and locate(game_id, data, data["program"])
    if not known:
        if not found:
            print("[added] The installer has not installed a program.")
            return
        data["program"] = f"windows:{found[0]['path']}"
    data["setup"] = None
    data["size"] = _size(root)
    _write(game_id, data)
    if str(setup).startswith("files:") and data["program"].startswith("windows:") and not data["folder"]:
        # Only the installer was in there.
        shutil.rmtree(files_of(game_id, data), ignore_errors=True)


def run(game_id):
    """Start a game, or its installer. Runs in the session, as the process of the application."""
    try:
        data = read(game_id)
        path = locate(game_id, data, data["setup"] or data["program"])
    except StorageError as e:
        print(f"[added] {game_id}: {e}", file=sys.stderr)
        return 1
    os.chdir(os.path.dirname(path))
    env = {**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1"}
    if programs.kind(path) == "linux":
        os.chmod(path, os.stat(path).st_mode | 0o755)
        os.execve(path, [path, *shlex.split(data["arguments"])], env)
    env.update(windows_environment(_home(game_id)))
    argv = [UMU, "msiexec", "/i", path] if path.lower().endswith(".msi") else [UMU, path]
    if not data["setup"]:
        os.execve(UMU, [*argv, *shlex.split(data["arguments"])], env)
    # When the player closes it, this process still has to look at the result.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    child = subprocess.Popen(argv, env=env, preexec_fn=lambda: signal.signal(signal.SIGTERM, signal.SIG_DFL))
    child.wait()
    _finish_setup(game_id)
    return 0
