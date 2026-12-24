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
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import (archives, auth, config, discovery, display, gpu, ipc, launchers, storage,
               telemetry, tls, uploads)

MAX_BODY = 1024 * 1024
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
        known = {i["id"]: i for i in launchers.load()["items"]}
        if not isinstance(app, str) or app not in known:
            raise ApiError(404, "Unknown launcher")
        if not known[app]["installed"]:
            raise ApiError(409, f"{known[app]['name']} is not installed")
        result = ipc.request("launch", app=app, restart=_flag(body, "restart"))
    elif action in ("hub", "resume", "stop", "close-window"):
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
    ("POST", "/api/resize"): (resize, True),
    ("POST", "/api/volume"): (volume, True),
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


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "KyberGaming"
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
        except (ApiError, storage.StorageError) as e:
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
                "Access-Control-Allow-Headers": "Authorization, Content-Type",
                "Access-Control-Max-Age": "600"})
            return self.send_body(b"", "text/plain", 204)
        method = "GET" if self.command == "HEAD" else self.command
        route = ROUTES.get((method, path))
        if route:
            handler, needs_login = route
            if needs_login:
                self.require_login()
            if method == "GET" or path == "/api/roms/upload_chunk":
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
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'")
        mime = MIME_TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        self.send_body(data, mime)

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
            self.start_response(code, "application/octet-stream", size - start)
            if self.command != "HEAD":
                f.seek(start)
                shutil.copyfileobj(f, self.wfile, 1024 * 1024)

    def log_request(self, code="-", size="-"):
        path = self.route_path()
        # Polled several times per minute: only problems are interesting.
        if path in ("/api/health", "/api/telemetry", "/api/session") and str(int(code)) < "400":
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
        self.tls_context = tls_context
        self.allow_http = config.env_flag("KYBER_ALLOW_HTTP")
        self.allowed_origins = {
            o.rstrip("/") for o in re.split(r"[\s,]+", os.environ.get("KYBER_ALLOWED_ORIGINS", "")) if o}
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
    threading.Thread(target=uploads.run_cleanup, daemon=True, name="uploads").start()
    try:
        server = DualStackServer(("::", config.CONTROL_PORT), authenticator, context)
    except OSError:
        server = Server(("0.0.0.0", config.CONTROL_PORT), authenticator, context)
    print(f"[control] Listening on port {config.CONTROL_PORT}")
    server.serve_forever()
