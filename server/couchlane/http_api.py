"""HTTP API of the control service, and the static files of the hub."""

import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import (added, archives, auth, captures, config, discovery, display, gpu, guests, ipc, keyboard, launchers,
               library, microphone, moments, performance, records, resume, saves, storage, telemetry, tls, uploads)

MAX_BODY = 1024 * 1024
MAX_PICTURE = 64 * 1024 * 1024
DESKTOP_ORIGINS = {"tauri://localhost", "http://tauri.localhost", "https://tauri.localhost"}
MIME_TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".json": "application/json",
    ".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".woff2": "font/woff2",
}


class ApiError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _integer(values, name, default=None):
    value = values.get(name, default)
    if isinstance(value, bool):
        raise ApiError(400, f"'{name}' must be a number")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(400, f"'{name}' must be a number") from None


def _flag(values, name):
    return str(values.get(name, "")).lower() in ("1", "true", "yes")


# --- Routes --------------------------------------------------------------

def health(h, _):
    checks = {"display": gpu.active_display() is not None and os.path.exists(
        f"/tmp/.X11-unix/X{config.DISPLAY.lstrip(':').split('.')[0]}")}
    try:
        with socket.create_connection(("127.0.0.1", config.STREAM_PORT), timeout=2):
            checks["stream"] = True
    except OSError:
        checks["stream"] = False
    checks["session"] = ipc.status().get("state") != "unavailable"
    ok = all(checks.values())
    h.send_json({"status": "ok" if ok else "starting", "checks": checks}, 200 if ok else 503)


def login(h, body):
    user, password = body.get("user"), body.get("password")
    if not isinstance(user, str) or not isinstance(password, str):
        raise ApiError(400, "'user' and 'password' are required")
    h.check_rate()
    if not h.server.auth.check_password(user, password):
        h.server.auth.limiter.fail(h.client_key)
        raise ApiError(401, "Wrong user or password")
    h.server.auth.limiter.reset(h.client_key)
    token, expires = h.server.auth.issue_token(_flag(body, "remember"))
    h.send_json({"token": token, "expires": expires, "user": h.server.auth.user})


def verify(h, _):
    h.send_json({"authenticated": True, "user": h.server.auth.user})


def resize(h, body):
    result = display.set_resolution(
        _integer(body, "width", 1920), _integer(body, "height", 1080), _integer(body, "rate", 60))
    h.send_json(result, 200 if result["status"] == "ok" else 422)


def session_status(h, _):
    h.send_json(ipc.status())


def session_action(h, body):
    action = body.get("action")
    if action == "launch":
        app = body.get("app")
        known = {i["id"]: i for i in (*launchers.load()["items"], *library.games())}
        if not isinstance(app, str) or app not in known:
            raise ApiError(404, "Unknown launcher")
        if not known[app]["installed"]:
            raise ApiError(409, f"{known[app]['name']} is not installed")
        result = ipc.request("launch", app=app, restart=_flag(body, "restart"))
    elif action == "resume" and body.get("window") is not None:
        result = ipc.request(action, window=_integer(body, "window"))
    elif action in ("mouse", "record"):
        result = ipc.request(action, enabled=_flag(body, "enabled"))
    elif action in ("hub", "menu", "resume", "stop", "close-window", "next-window", "save-replay"):
        result = ipc.request(action)
    else:
        raise ApiError(400, "Unknown action")
    h.send_json(result, 200 if result.get("status") == "ok" else 409)


def volume(h, body):
    level = max(0, min(100, _integer(body, "level")))
    res = subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"], capture_output=True)
    if res.returncode != 0:
        raise ApiError(503, "The audio server is not available")
    h.send_json({"status": "ok", "volume": level})


def read_volume():
    try:
        res = subprocess.run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"(\d+)%", res.stdout)
    return int(found[1]) if found else None


# --- Library ---------------------------------------------------------------

def games(h, _):
    """Installed games, with the time played through this server."""
    played, favorites, hidden = records.activity(), records.favorites(), records.hidden()
    collections = records.collections()
    left = resume.games() if records.settings()["resume"] else ()
    found = []
    for game in library.games():
        own = played.get(game["id"], {"last": 0, "seconds": 0})
        found.append({**game, "last_played": max(game["last_played"], own["last"]),
                      "seconds": max(game["seconds"], own["seconds"]), "favorite": game["id"] in favorites,
                      "hidden": game["id"] in hidden, "performance": performance.status(game["id"]),
                      "resumes": game["id"] in left,
                      "collections": [name for name, ids in collections.items() if game["id"] in ids]})
    waiting = added.installing()
    for game in found:
        if game["id"] in waiting:
            game["progress"] = waiting.pop(game["id"])[1]
    found += [{"id": key, "store": "own", "name": name, "size": 0, "last_played": 0, "seconds": 0, "installed": False,
               "progress": progress, "cover": False, "hero": False, "launcher": None, "favorite": False, "hidden": False,
               "performance": None, "resumes": False, "collections": []} for key, (name, progress) in waiting.items()]
    disk = shutil.disk_usage(config.GAMES_DIR)
    h.send_json({"games": found, "activity": played, "favorites": favorites,
                 "disk": {"free": disk.free, "total": disk.total}})


def artwork(h, query):
    path = library.artwork(query.get("id", ""), query.get("kind", "cover"))
    if not path:
        raise ApiError(404, "There is no picture")
    h.send_picture(path)


def _known(body, *items):
    if body.get("id") not in {item["id"] for item in (*items, *library.games())}:
        raise ApiError(404, "Unknown application")


def hide(h, body):
    _known(body)
    records.set_hidden(body["id"], _flag(body, "hidden"))
    h.send_json({"status": "ok"})


def collect(h, body):
    _known(body)
    try:
        found = records.set_in_collection(body.get("name"), body["id"], _flag(body, "member"))
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    h.send_json({"status": "ok", "collections": list(found)})


def change_performance(h, body):
    _known(body, *launchers.load()["items"])
    if not performance.available(body["id"]):
        raise ApiError(400, "This application has no frame limit")
    try:
        choice = records.set_performance(body["id"], body.get("fps"), body.get("overlay"))
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    h.send_json({"status": "ok", **choice})


def invitation(h, body):
    guests.invite() if _flag(body, "active") else guests.end()
    h.send_json(guests.status(h.server.auth))


def favorite(h, body):
    _known(body, *launchers.load()["items"])
    h.send_json({"status": "ok", "favorites": records.set_favorite(body["id"], _flag(body, "favorite"))})


def settings(h, _):
    h.send_json({**records.settings(), "volume": read_volume()})


def change_settings(h, body):
    try:
        h.send_json(records.change_settings(body))
    except ValueError as e:
        raise ApiError(400, str(e)) from None


# --- Games that come from no store ------------------------------------------------

def _not_running(game):
    if ipc.status().get("app") == game:
        raise ApiError(409, "Close the game first")


def add_file(h, body):
    if body.get("update") is not None:
        _not_running(body["update"])
    h.send_json(added.install(body.get("file"), body.get("name"), body.get("update")))


def change_added(h, body):
    _not_running(body.get("id"))
    h.send_json(added.change(body.get("id"), body))


def remove_added(h, body):
    _not_running(body.get("id"))
    h.send_json(added.remove(body.get("id")))


# --- Saves -----------------------------------------------------------------

def list_saves(h, _):
    state = saves.status()
    # Reading the list during a backup would show half of it.
    h.send_json({**state, "saves": saves.backups() if state["available"] and not state["running"] else []})


def back_up_saves(h, _):
    state = saves.status()
    if not state["available"]:
        raise ApiError(503, "Ludusavi is not installed on the server")
    if not saves.start_backup():
        raise ApiError(409, "A backup is already running")
    h.send_json(saves.status())


def restore_save(h, body):
    if ipc.status().get("app"):
        raise ApiError(409, "Close the running application first, it could overwrite the save")
    h.send_json(saves.restore(body.get("game"), body.get("id")))


def watch_sessions(wait=5):
    """Back up the saves each time an application was closed."""
    before = None
    while True:
        state = ipc.status()
        if state.get("state") != "unavailable":
            app = state.get("app")
            if before and app != before and records.settings()["backup"]:
                saves.start_backup()
            before = app
        time.sleep(wait)


# --- Running application ---------------------------------------------------------

def preview(h, _):
    if not ipc.status().get("preview"):
        raise ApiError(404, "There is no picture")
    h.send_picture(config.PREVIEW_FILE)


def _type(h, action):
    """Text goes to the application, even when it is asked for from the hub."""
    if ipc.status().get("view") == "hub":
        result = ipc.request("resume")
        if result.get("status") != "ok":
            raise ApiError(409, "Nothing is running")
        time.sleep(0.5)
    try:
        h.send_json(action())
    except keyboard.KeyboardError as e:
        raise ApiError(400, str(e)) from None


def screenshot(h, _):
    state = ipc.status()
    if state.get("view") == "hub" and state.get("app"):
        ipc.request("resume")
        time.sleep(0.6)
    result = captures.take(state.get("app"))
    if state.get("view") == "hub" and state.get("app"):
        ipc.request("menu" if state.get("menu") else "hub")
    h.send_json(result)


def capture_file(h, query):
    full = captures.path(query.get("name"))
    if not full.endswith(".mp4"):
        h.send_picture(full)
    elif not query.get("poster"):
        h.send_file(full)
    elif os.path.isfile(captures.poster(query["name"])):
        h.send_picture(captures.poster(query["name"]))
    else:
        raise ApiError(404, "This video has no picture")


# --- Moments ---------------------------------------------------------------------

def save_moment(h, _):
    result = ipc.request("save-moment")
    h.send_json(result, 200 if result.get("status") == "ok" else 409)


def play_moment(h, body):
    result = ipc.request("play-moment", id=body.get("id"))
    h.send_json(result, 200 if result.get("status") == "ok" else 409)


def share_moment(h, body):
    active = _flag(body, "active")
    result = moments.share(body.get("id"), active, body.get("message"))
    if not active:
        _send_away(body["id"])
    h.send_json(result)


def _send_away(moment):
    """The friend who plays this moment leaves with the link."""
    if _played_by_friend(ipc.status()) == moment:
        ipc.request("stop")


def delete_moment(h, body):
    result = moments.delete(body.get("id"))
    _send_away(body["id"])
    h.send_json(result)


def _moment_file(h, moment, kind):
    path = moments.file(moment, kind)
    h.send_picture(path) if kind == "picture" else h.send_file(path)


def moment_file(h, query):
    _moment_file(h, query.get("id"), query.get("kind"))


def _video(h, moment, kind="clip"):
    """An address for the player of a browser, which cannot send a login."""
    moments.file(moment, kind)
    return f"/api/captures/download?ticket={h.server.auth.issue_download(f'moments:{moment}:{kind}')}"


def moment_ticket(h, body):
    h.send_json({"status": "ok", "url": _video(h, body.get("id"), "try" if body.get("try") else "clip")})


def _opened(h):
    """The moment of the link in the header. It opens this moment and nothing else."""
    scheme, _, key = h.headers.get("Authorization", "").partition(" ")
    h.check_rate()
    moment = moments.opened(key.strip()) if scheme.lower() == "moment" else None
    if not moment:
        h.server.auth.limiter.fail(h.client_key)
        raise ApiError(401, "This link does not work anymore")
    return moment


def shared_moment(h, _):
    moment = _opened(h)
    info = moments.shared(moment)
    state = ipc.status()
    ready = _played_by_friend(state) == moment and state.get("state") == "running" and state.get("view") == "app"
    h.send_json({"status": "ok", **info, "video": _video(h, moment) if info["clip"] else None, "ready": ready})


def shared_file(h, query):
    moment, kind = _opened(h), query.get("kind")
    if kind not in ("picture", "clip"):
        raise ApiError(404, "There is no such file")
    _moment_file(h, moment, kind)


def _played_by_friend(state):
    playing = (state.get("moment") or {}).get("playing") or {}
    return playing.get("id") if playing.get("friend") else None


_starting = threading.Lock()


def play_shared(h, _):
    """Start the moment, and let the friend join with a controller."""
    moment = _opened(h)
    # Two friends with the same link can click at the same time.
    with _starting:
        token = _start_shared(h, moment)
    h.send_json({"status": "ok", "token": token})


def _start_shared(h, moment):
    current = guests.status(h.server.auth)
    state = ipc.status()
    if current["active"] and _played_by_friend(state) == moment:
        # They come back after a lost connection, or bring somebody along.
        return current["token"]
    if state.get("state") != "idle" or any(guests.players()):
        raise ApiError(409, "Somebody is playing. Try again later")
    # An invitation that the host has forgotten. Its link must not open this moment.
    guests.end()
    # Invited first: the session manager ends the invitation together with the moment.
    guests.invite()
    # The friend is here already, so the time to open a link does not apply.
    guests.opened()
    token = guests.status(h.server.auth)["token"]
    result = {}
    try:
        result = ipc.request("play-moment", id=moment, friend=True)
    finally:
        if result.get("status") != "ok" or result.get("state") == "idle":
            guests.end()
    if result.get("status") != "ok" or result.get("state") == "idle":
        raise ApiError(409, result.get("error") or "The moment cannot be played now")
    return token


def _invited_game(h):
    """The game that a guest is about to see: its name and its picture, and nothing else."""
    scheme, _, token = h.headers.get("Authorization", "").partition(" ")
    h.check_rate()
    if scheme.lower() != "bearer" or not guests.is_current(h.server.auth.guest(token.strip())):
        h.server.auth.limiter.fail(h.client_key)
        raise ApiError(401, "This invitation has ended")
    guests.opened()
    app = ipc.status().get("app") or ""
    try:
        app = moments.source(app)
    except moments.MomentError:
        app = ""
    return next((game for game in library.games() if game["id"] == app), None)


def invited(h, _):
    game = _invited_game(h)
    h.send_json({"status": "ok", "name": game["name"] if game else None})


def invited_picture(h, _):
    game = _invited_game(h)
    path = game and (library.artwork(game["id"], "hero") or library.artwork(game["id"], "cover"))
    if not path:
        raise ApiError(404, "There is no picture")
    h.send_picture(path)


def capture_ticket(h, body):
    captures.path(body.get("name"))
    ticket = h.server.auth.issue_download("captures:" + body["name"])
    h.send_json({"status": "ok", "url": f"/api/captures/download?ticket={ticket}"})


def capture_download(h, query):
    kind, _, name = (h.server.auth.download_path(query.get("ticket", "")) or "").partition(":")
    if kind not in ("captures", "moments"):
        raise ApiError(401, "This download link has expired")
    h.send_file(captures.path(name) if kind == "captures" else moments.file(*name.split(":")))


def download_ticket(h, body):
    full, rel = storage.resolve_existing(body.get("path"))
    if not os.path.isfile(full):
        raise storage.StorageError("Only files can be downloaded")
    ticket = h.server.auth.issue_download(rel)
    h.send_json({"status": "ok", "url": f"/api/roms/download?ticket={ticket}"})


def download(h, query):
    path = query.get("path")
    if query.get("ticket"):
        path = h.server.auth.download_path(query["ticket"])
        if not path:
            raise ApiError(401, "This download link has expired")
    else:
        h.require_login()
    full, _ = storage.resolve_existing(path)
    if not os.path.isfile(full):
        raise storage.StorageError("Only files can be downloaded")
    h.send_file(full)


def upload_chunk(h, query):
    length = h.content_length()
    result = uploads.save_chunk(
        query.get("upload_id"), query.get("filename", ""), query.get("target_path", ""),
        _integer(query, "chunk_index"), _integer(query, "total_chunks"),
        _integer(query, "total_size"), _integer(query, "chunk_offset"), h.rfile, length)
    h.body_read = True
    h.send_json(result)


def speak(h, query):
    rate, length = _integer(query, "rate", 48000), h.content_length()
    if rate not in microphone.RATES or length % 2 or length > microphone.MAX_BYTES:
        raise ApiError(400, "This is not a piece of sound")
    data = h.rfile.read(length)
    h.body_read = True
    try:
        h.server.microphone.play(data, rate)
    except OSError as e:
        raise ApiError(503, f"The microphone does not work: {e.strerror}") from None
    h.send_json({"status": "ok"})


def _json(function, *names):
    return lambda h, values: h.send_json(function(*(values.get(n) for n in names)))


# path: (method, handler, needs login)
ROUTES = {
    ("GET", "/api/health"): (health, False),
    ("POST", "/api/auth/login"): (login, False),
    ("GET", "/api/auth/verify"): (verify, True),
    ("GET", "/api/system"): (lambda h, _: h.send_json(telemetry.system_info()), True),
    ("GET", "/api/telemetry"): (lambda h, _: h.send_json(telemetry.read(ipc.status())), True),
    ("GET", "/api/launchers"): (lambda h, _: h.send_json(launchers.load()), True),
    ("GET", "/api/session"): (session_status, True),
    ("POST", "/api/session"): (session_action, True),
    ("GET", "/api/session/preview"): (preview, True),
    ("POST", "/api/text"): (lambda h, b: _type(h, lambda: keyboard.type_text(b.get("text"))), True),
    ("POST", "/api/keys"): (lambda h, b: _type(h, lambda: keyboard.press(b.get("keys"))), True),
    ("GET", "/api/library"): (games, True),
    ("GET", "/api/library/art"): (artwork, True),
    ("POST", "/api/library/favorite"): (favorite, True),
    ("POST", "/api/library/hidden"): (hide, True),
    ("POST", "/api/library/collection"): (collect, True),
    ("POST", "/api/library/performance"): (change_performance, True),
    ("GET", "/api/added"): (_json(added.listing), True),
    ("GET", "/api/added/game"): (_json(added.details, "id"), True),
    ("GET", "/api/added/folders"): (_json(added.folders), True),
    ("POST", "/api/added/download"): (_json(added.download, "url"), True),
    ("POST", "/api/added/cancel"): (_json(added.cancel, "id"), True),
    ("POST", "/api/added/delete-download"): (_json(added.delete_download, "name"), True),
    ("POST", "/api/added/install"): (add_file, True),
    ("POST", "/api/added/adopt"): (_json(added.adopt, "folder", "name"), True),
    ("POST", "/api/added/change"): (change_added, True),
    ("POST", "/api/added/remove"): (remove_added, True),
    ("POST", "/api/added/cover"): (_json(added.set_cover, "id", "file"), True),
    ("GET", "/api/guests"): (lambda h, _: h.send_json(guests.status(h.server.auth)), True),
    ("POST", "/api/guests"): (invitation, True),
    ("GET", "/api/settings"): (settings, True),
    ("POST", "/api/settings"): (change_settings, True),
    ("GET", "/api/saves"): (list_saves, True),
    ("POST", "/api/saves/backup"): (back_up_saves, True),
    ("POST", "/api/saves/restore"): (restore_save, True),
    ("GET", "/api/moments"): (_json(moments.listing), True),
    ("POST", "/api/moments"): (save_moment, True),
    ("POST", "/api/moments/play"): (play_moment, True),
    ("POST", "/api/moments/share"): (share_moment, True),
    ("POST", "/api/moments/ticket"): (moment_ticket, True),
    ("POST", "/api/moments/delete"): (delete_moment, True),
    ("GET", "/api/moments/file"): (moment_file, True),
    # These check the secret of a link themselves.
    ("GET", "/api/invited"): (invited, False),
    ("GET", "/api/invited/picture"): (invited_picture, False),
    ("GET", "/api/shared"): (shared_moment, False),
    ("GET", "/api/shared/file"): (shared_file, False),
    ("POST", "/api/shared/play"): (play_shared, False),
    ("GET", "/api/captures"): (_json(captures.listing), True),
    ("POST", "/api/captures"): (screenshot, True),
    ("GET", "/api/captures/file"): (capture_file, True),
    ("POST", "/api/captures/delete"): (_json(captures.delete, "name"), True),
    ("POST", "/api/captures/ticket"): (capture_ticket, True),
    ("GET", "/api/captures/download"): (capture_download, False),
    ("POST", "/api/resize"): (resize, True),
    ("POST", "/api/volume"): (volume, True),
    ("POST", "/api/microphone"): (speak, True),
    ("GET", "/api/roms/browse"): (_json(storage.browse, "path"), True),
    ("GET", "/api/roms/download"): (download, False),
    ("POST", "/api/roms/download_ticket"): (download_ticket, True),
    ("POST", "/api/roms/create_folder"): (_json(storage.create_folder, "path", "folder_name"), True),
    ("POST", "/api/roms/delete"): (_json(storage.delete, "path"), True),
    ("POST", "/api/roms/extract"): (
        lambda h, b: h.send_json(archives.extract(b.get("path"), _flag(b, "delete_archive"))), True),
    ("POST", "/api/roms/upload_chunk"): (upload_chunk, True),
    ("POST", "/api/roms/cancel_upload"): (_json(uploads.cancel, "upload_id"), True),
    ("GET", "/api/tls/fingerprint"): (
        lambda h, _: h.send_json({"has_tls": True, "fingerprint_sha256": tls.fingerprint()}), False),
    # Kept for desktop clients up to 1.0.5. Safe as a GET because the login header is required.
    ("GET", "/api/resize"): (resize, True),
}
# Their body is data, and their values are in the address.
RAW = {"/api/roms/upload_chunk", "/api/microphone"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Couchlane"
    sys_version = ""
    timeout = 60

    # --- Request -------------------------------------------------------

    @property
    def client_key(self):
        return auth.client_key(self.client_address[0], self.headers)

    def check_rate(self):
        wait = self.server.auth.limiter.retry_after(self.client_key)
        if wait:
            self.extra_headers["Retry-After"] = str(wait)
            raise ApiError(429, f"Too many failed logins, try again in {wait} seconds")

    def require_login(self):
        allowed, attempted = self.server.auth.authenticate(self.client_address[0], self.headers)
        if attempted:
            self.check_rate()
            if not allowed:
                self.server.auth.limiter.fail(self.client_key)
        if not allowed:
            raise ApiError(401, "Login required")

    def content_length(self):
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(411, "A Content-Length is required")
        value = self.headers.get("Content-Length", "0")
        if not value.isdigit():
            raise ApiError(400, "Invalid Content-Length")
        return int(value)

    def read_json(self):
        length = self.content_length()
        if length > MAX_BODY:
            raise ApiError(413, "The request is too large")
        data = self.rfile.read(length)
        self.body_read = True
        if len(data) != length:
            raise ApiError(400, "Incomplete request")
        try:
            body = json.loads(data or b"{}")
        except ValueError:
            raise ApiError(400, "The request is not valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(400, "A JSON object is expected")
        return body

    def allowed_origin(self):
        """The web client runs on another port of the same host, so it needs CORS."""
        origin = self.headers.get("Origin")
        if not origin:
            return None
        if origin in DESKTOP_ORIGINS or origin in self.server.allowed_origins:
            return origin
        try:
            same = urlsplit(origin).hostname == urlsplit(f"//{self.headers.get('Host', '')}").hostname
        except ValueError:
            return None
        return origin if same and urlsplit(origin).hostname else None

    def handle_request(self):
        self.extra_headers = {}
        self.body_read = self.command in ("GET", "HEAD", "OPTIONS") and not self.headers.get("Content-Length")
        self.started = False
        try:
            self.dispatch()
        except (ApiError, storage.StorageError, saves.SavesError, moments.MomentError) as e:
            self.send_json({"status": "error", "error": str(e)}, e.code)
        except ipc.SessionUnavailable as e:
            self.send_json({"status": "error", "error": str(e)}, 503)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            self.close_connection = True
        except Exception as e:
            print(f"[control] {self.command} {self.route_path()}: {type(e).__name__}: {e}")
            if self.started:
                self.close_connection = True
            else:
                self.send_json({"status": "error", "error": "Internal error, see the server log"}, 500)

    do_GET = do_HEAD = do_POST = do_OPTIONS = handle_request

    def route_path(self):
        # A request line that could not be parsed leaves no path at all.
        try:
            return urlsplit(getattr(self, "path", "")).path
        except ValueError:
            return ""

    def dispatch(self):
        local = auth.is_loopback(self.client_address[0])
        if not local and not self.server.allow_http and not isinstance(self.connection, ssl.SSLSocket):
            raise ApiError(403, "Use https:// to reach this server")
        path = self.route_path()
        if self.command == "OPTIONS":
            self.extra_headers.update({
                "Access-Control-Allow-Methods": "GET, POST",
                "Access-Control-Allow-Headers": "Authorization, Content-Type, If-None-Match",
                "Access-Control-Max-Age": "600"})
            return self.send_body(b"", "text/plain", 204)
        method = "GET" if self.command == "HEAD" else self.command
        route = ROUTES.get((method, path))
        if route:
            handler, needs_login = route
            if needs_login:
                self.require_login()
            if method == "GET" or path in RAW:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                return handler(self, {k: v[0] for k, v in query.items()})
            return handler(self, self.read_json())
        if path.startswith("/api/"):
            exists = any(p == path for _, p in ROUTES)
            raise ApiError(405 if exists else 404, "Method not allowed" if exists else "Not found")
        if method != "GET":
            raise ApiError(405, "Method not allowed")
        if path in ("/", "/hub"):
            self.extra_headers["Location"] = "/hub/"
            return self.send_body(b"", "text/plain", 302)
        if path.startswith("/shared/"):
            return self.send_static(config.SHARED_WEB_DIR, path[len("/shared/"):])
        if path.startswith("/hub/"):
            return self.send_static(config.HUB_DIR, path[len("/hub/"):] or "index.html")
        raise ApiError(404, "Not found")

    # --- Response ------------------------------------------------------

    def start_response(self, code, content_type, length):
        self.started = True
        if not self.body_read:
            # The rest of the request would be read as the next one.
            self.close_connection = True
        self.send_response(code)
        origin = self.allowed_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in self.extra_headers.items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def send_body(self, data, content_type, code=200):
        self.start_response(code, content_type, len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, value, code=200):
        self.extra_headers["Cache-Control"] = "no-store"
        self.send_body(json.dumps(value).encode("utf-8"), "application/json", code)

    def send_static(self, base, relative):
        base = os.path.realpath(base)
        full = os.path.realpath(os.path.join(base, unquote(relative)))
        if not full.startswith(base + os.sep) or not os.path.isfile(full):
            raise ApiError(404, "Not found")
        with open(full, "rb") as f:
            data = f.read()
        self.extra_headers["Cache-Control"] = "no-cache"
        self.extra_headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "frame-ancestors 'none'; base-uri 'none'")
        mime = MIME_TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        self.send_body(data, mime)

    def send_picture(self, path):
        info = os.stat(path)
        tag = f'"{info.st_mtime_ns:x}-{info.st_size:x}"'
        self.extra_headers.update({"ETag": tag, "Cache-Control": "private, no-cache"})
        if self.headers.get("If-None-Match") == tag:
            return self.send_body(b"", "image/png", 304)
        if info.st_size > MAX_PICTURE:
            raise ApiError(404, "This picture is too large")
        with open(path, "rb") as f:
            data = f.read()
        kind = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg" if data.startswith(b"\xff\xd8") \
            else "image/webp" if data[8:12] == b"WEBP" else None
        if not kind:
            raise ApiError(404, "This is not a picture")
        self.send_body(data, kind)

    def send_file(self, path):
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            start, code = 0, 200
            asked = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))
            if asked and int(asked[1]) < size:
                start, code = int(asked[1]), 206
                self.extra_headers["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
            self.extra_headers["Accept-Ranges"] = "bytes"
            self.extra_headers["Content-Disposition"] = (
                "attachment; filename*=UTF-8''" + quote(os.path.basename(path), safe=""))
            self.start_response(code, "video/mp4" if path.endswith(".mp4") else "application/octet-stream", size - start)
            if self.command != "HEAD":
                f.seek(start)
                shutil.copyfileobj(f, self.wfile, 1024 * 1024)

    def log_request(self, code="-", size="-"):
        path = self.route_path()
        # Polled several times per minute: only problems are interesting.
        if path in ("/api/health", "/api/telemetry", "/api/session", "/api/microphone") and str(int(code)) < "400":
            return
        self.log_message("%s %s -> %s", self.command or "?", path, int(code))

    def log_error(self, format, *args):
        # Browsers open spare connections that they never use.
        if not format.startswith("Request timed out"):
            self.log_message(format, *args)

    def log_message(self, format, *args):
        # Never print a query string or raw input: they can hold secrets or control characters.
        message = re.sub(r"\?\S*", "", format % args)
        # One write, so that lines of parallel requests do not mix.
        sys.stdout.write("[control] " + "".join(c if c.isprintable() else "?" for c in message)[:300] + "\n")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, address, authenticator, tls_context=None):
        self.auth = authenticator
        self.microphone = microphone.Microphone()
        self.tls_context = tls_context
        self.allow_http = config.env_flag("COUCHLANE_ALLOW_HTTP")
        self.allowed_origins = {
            o.rstrip("/") for o in re.split(r"[\s,]+", os.environ.get("COUCHLANE_ALLOWED_ORIGINS", "")) if o}
        self.slots = threading.BoundedSemaphore(128)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def finish_request(self, request, client_address):
        """HTTP and HTTPS share the port. Runs in the worker thread, so a slow client
        cannot block the others."""
        request.settimeout(10)
        try:
            first = request.recv(1, socket.MSG_PEEK)
            if first == b"\x16" and self.tls_context:
                request = self.tls_context.wrap_socket(request, server_side=True)
        except OSError:
            return
        if not first:
            return
        try:
            Handler(request, client_address, self)
        finally:
            # wrap_socket detached the original socket, so the caller cannot close it.
            if isinstance(request, ssl.SSLSocket):
                try:
                    request.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                request.close()

    def handle_error(self, request, client_address):
        print(f"[control] Request from {client_address[0]} failed:")
        traceback.print_exc()


class DualStackServer(Server):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def main():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config.TLS_CERT, config.TLS_KEY)
    authenticator = auth.Authenticator.load()
    discovery.start()
    added.clean()
    threading.Thread(target=uploads.run_cleanup, daemon=True, name="uploads").start()
    threading.Thread(target=watch_sessions, daemon=True, name="saves").start()
    try:
        server = DualStackServer(("::", config.CONTROL_PORT), authenticator, context)
    except OSError:
        server = Server(("0.0.0.0", config.CONTROL_PORT), authenticator, context)
    print(f"[control] Listening on port {config.CONTROL_PORT}")
    server.serve_forever()
