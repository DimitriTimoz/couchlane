"""Run the hub and the web client without a container, for tests and for design work.

The control API is the real one. Applications are simulated and there is no stream.
    python3 tests/dev_server.py
"""

import contextlib
import http.server
import json
import os
import shutil
import signal
import socketserver
import ssl
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from helpers import ROOT
from kyber_gaming import auth, config, http_api, launchers, telemetry, tls

CREDENTIALS = {"user": "gamer", "password": "test-password", "token_key": "ab" * 32, "kiosk_token": "kiosk"}


class FakeSession(socketserver.StreamRequestHandler):
    state = {"state": "idle", "view": "hub", "app": None, "next": None, "seconds": 0, "error": None}
    log = []

    def handle(self):
        request, state = json.loads(self.rfile.readline()), self.state
        action = request.pop("action")
        if action != "status":
            self.log.append(action)
        if action == "launch":
            if request["app"] == "heroic":
                state.update(error="heroic closed before showing a window")
            else:
                state.update(state="starting", app=request["app"], error=None)
                threading.Timer(1.5, lambda: state["app"] and state.update(state="running")).start()
        elif action == "stop":
            state.update(state="idle", app=None)
        self.wfile.write(json.dumps({"status": "ok", **state}).encode() + b"\n")


class WebClient(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = path.split("?")[0]
        page = "desktop-client/ui" if path.startswith("/desktop/") else "webclient"
        path = path.removeprefix("/desktop").removeprefix("/webclient")
        folder = os.path.join(ROOT, "" if path.startswith("/shared/") else page)
        return os.path.join(folder, os.path.normpath(path).lstrip("/")) if path != "/" else folder + "/index.html"

    def end_headers(self):
        # The same headers as the real stream server.
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def main():
    # A shell starts background jobs with SIGINT ignored, so tests stop this with SIGTERM.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    root = os.path.realpath(tempfile.mkdtemp(prefix="kyber-dev-", dir="/tmp"))
    roms = os.path.join(root, "roms")
    for folder in ("eglantine/games", "eglantine/keys", "eglantine/firmware", "eglantine/updates", "eglantine/dlc"):
        os.makedirs(os.path.join(roms, folder))
    for name in ("A game.nsp", "Another <b>game.xci", "pack.zip"):
        with open(os.path.join(roms, "eglantine/games", name), "wb") as f:
            f.write(os.urandom(2048))
    real_load = launchers.load

    def load():
        data = real_load()
        for item in data["items"]:
            item["installed"] = item["id"] != "retroarch"
        return data

    system = {"hostname": "Living room", "gpu": "RTX 3060", "accelerated": True, "encoder": "nvenc",
              "resolution": "1920x1080 60Hz", "display": "nvidia", "version": config.version(), "mode": None}
    patch.multiple(config, ROMS_DIR=roms, UPLOAD_DIR=os.path.join(root, "uploads"), KEY_DIRS=[],
                   FIRMWARE_DIR=os.path.join(root, "firmware"), RUN_DIR=root,
                   SESSION_SOCKET=os.path.join(root, "session.sock"), HUB_DIR=os.path.join(ROOT, "hub"),
                   SHARED_WEB_DIR=os.path.join(ROOT, "shared"),
                   LAUNCHERS_FILE=os.path.join(ROOT, "config/launchers.json")).start()
    patch.object(launchers, "load", load).start()
    patch.object(telemetry, "system_info", lambda: system).start()
    patch.multiple(config, TLS_CERT=os.path.join(root, "cert.pem"), TLS_KEY=os.path.join(root, "key.pem")).start()
    with contextlib.redirect_stdout(sys.stderr):
        tls.ensure_certificate((os.getuid(), os.getgid()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config.TLS_CERT, config.TLS_KEY)
    session = socketserver.ThreadingUnixStreamServer(config.SESSION_SOCKET, FakeSession)
    api = http_api.Server(("127.0.0.1", 0), auth.Authenticator(CREDENTIALS), context)
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), WebClient)
    for server in (session, api, web):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps({
        "hub": f"http://127.0.0.1:{api.server_port}/hub/#kiosk=kiosk",
        "web": f"http://127.0.0.1:{web.server_port}/webclient/#control={api.server_port}",
        "desktop": f"http://127.0.0.1:{web.server_port}/desktop/",
        "port": api.server_port, "user": CREDENTIALS["user"], "password": CREDENTIALS["password"], "roms": roms}), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
