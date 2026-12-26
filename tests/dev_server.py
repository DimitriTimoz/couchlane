"""Run the hub and the web client without a container, for tests and for design work.

The control API is the real one. Applications are simulated and there is no stream.
    python3 tests/dev_server.py
"""

import contextlib
import http.server
import io
import json
import os
import shutil
import signal
import socketserver
import ssl
import struct
import sys
import tarfile
import tempfile
import threading
import time
from unittest.mock import patch

from helpers import ROOT
from couchlane import added, archives, auth, config, guests, http_api, launchers, library, microphone, moments, performance, pictures, records, resume, saves, telemetry, tls

CREDENTIALS = {"user": "gamer", "password": "test-password", "token_key": "ab" * 32, "kiosk_token": "kiosk"}


class FakeSession(socketserver.StreamRequestHandler):
    state = {"state": "idle", "view": "hub", "app": None, "next": None, "seconds": 0, "error": None, "windows": [],
             "menu": False, "paused": False, "background": False, "preview": None, "connected": True, "mouse": False,
             "video": {"recording": False, "recorded": 0, "replay": 40, "saving": False, "error": None},
             "moment": {"saving": False, "last": None, "error": None, "available": False, "playing": None}}

    def handle(self):
        request, state = json.loads(self.rfile.readline()), self.state
        action = request.pop("action")
        if action == "launch":
            if request["app"] == "heroic":
                state.update(error="heroic closed before showing a window")
            else:
                state.update(state="starting", app=request["app"], error=None)
                threading.Timer(1.5, lambda: state["app"] and state.update(
                    state="running", seconds=4000, preview=int(time.time() * 1000), windows=[
                        {"id": 1, "title": "Main window", "minimized": False, "active": True},
                        {"id": 2, "title": "Mission planner", "minimized": True, "active": False}])).start()
            state["moment"] = {**state["moment"], "available": request["app"].startswith("snes-"), "playing": None}
        elif action == "play-moment":
            playing = {**moments.playing(moments.PREFIX + request["id"]), "friend": request.get("friend", False)}
            state.update(state="starting", app=moments.PREFIX + request["id"], error=None)
            state["moment"] = {**state["moment"], "available": True, "playing": playing}
            threading.Timer(1.5, lambda: state["app"] and state.update(
                state="running", view="app" if playing["friend"] else "hub", preview=int(time.time() * 1000))).start()
        elif action == "save-moment":
            state["moment"] = {**state["moment"], "last": "0" * 16}
        elif action == "stop":
            state["moment"] = {**state["moment"], "available": False, "playing": None}
            state.update(view="hub")
            state.update(state="idle", app=None, menu=False, windows=[], preview=None, mouse=False)
        elif action == "mouse":
            state.update(mouse=request["enabled"], menu=False)
        elif action == "record":
            state["video"] = {**state["video"], "recording": request["enabled"]}
            state.update(menu=state["menu"] and not request["enabled"])
        elif action in ("menu", "hub", "resume"):
            # The browser of the tests always shows the hub, as if the game was left at once.
            state.update(menu=action == "menu")
        tuned = performance.status(state["app"]) if state["app"] else None
        self.wfile.write(json.dumps({"status": "ok", **state, "performance": tuned, "guests": guests.invited()}).encode() + b"\n")


NAMES = """Alan Wake 2|Animal Well|Astroneer|Baldur's Gate 3|Balatro|Brotato|Celeste|Citizen Sleeper|Control|Cuphead|
Cyberpunk 2077|Dave the Diver|Death Stranding|Deep Rock Galactic|Disco Elysium|Divinity: Original Sin 2|Dead Cells|Elden Ring|
Factorio|Fez|Firewatch|Forza Horizon 5|Gris|Hades|Hades II|Half-Life 2|Hollow Knight|Inside|Into the Breach|It Takes Two|
Kerbal Space Program|Kentucky Route Zero|The Last Campfire|Limbo|Lies of P|Metaphor: ReFantazio|Microsoft Flight Simulator 2024|
Neon White|No Man's Sky|Nine Sols|Ori and the Will of the Wisps|Outer Wilds|Pentiment|Persona 5 Royal|Portal 2|Prey|Rain World|
Red Dead Redemption 2|Resident Evil 4|Return of the Obra Dinn|Satisfactory|Sea of Stars|Sekiro: Shadows Die Twice|
Sid Meier's Civilization VI|Slay the Spire|Stardew Valley|Subnautica|The Talos Principle 2|Terraria|Titanfall 2|Tunic|
Undertale|Vampire Survivors|The Witcher 3: Wild Hunt|The Witness|XCOM 2|Yakuza 0|140|7 Days to Die""".replace("\n", "").split("|")


def drawing(width, height, seed):
    """A picture that stands for the art of a game: no real art belongs in this repository."""
    a, b = ((seed * 53) % 160 + 40, (seed * 97) % 120 + 20, (seed * 31) % 170 + 40), ((seed * 71) % 70, 20, (seed * 13) % 90)
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            t = (y / height + x / width) / 2
            band = 26 if (x + y * 2 + seed * 9) // (width // 3) % 2 else 0
            row += bytes(min(255, int(p + (q - p) * t) + band) for p, q in zip(a, b))
        rows.append(bytes(row))
    return pictures.png(width, height, rows)


def fake_library(root):
    """Every state a game can have, in a library that needs filters and a search."""
    folder = os.path.join(root, "art")
    os.makedirs(folder)
    for i in range(12):
        for kind, size in (("cover", (80, 120)), ("hero", (192, 62))):
            with open(os.path.join(folder, f"{kind}{i}.png"), "wb") as f:
                f.write(drawing(*size, i + 1))
    now, found = int(time.time()), []
    for i, name in enumerate(NAMES):
        store = ("steam", "steam", "steam", "epic", "gog", "steam", "snes")[i % 7]
        found.append({
            "id": f"{store}-{1000 + i}", "store": store, "name": name, "size": (i * 7919 % 120 + 1) * 10 ** 9,
            "last_played": now - i * 40000 if i % 3 == 0 else 0, "seconds": i * 5000 if i % 3 == 0 else 0,
            "installed": i != 7, "progress": 42 if i == 7 else None, "cover": i % 6 != 5, "hero": i % 6 != 5,
            "launcher": {"steam": "steam", "snes": "retroarch"}.get(store, "heroic")})
    by_id = {game["id"]: i for i, game in enumerate(found)}
    # For the pictures of the documentation: a folder with cover0.png, hero0.png, cover1.png...
    drawn = os.environ.get("COUCHLANE_ART")
    if drawn:
        for game in found:
            game.update(cover=True, hero=True)
        return found, lambda game, kind: os.path.join(drawn, f"{kind}{by_id[game]}.png") if game in by_id else None
    return found, lambda game, kind: os.path.join(folder, f"{kind}{by_id[game] % 12}.png") if game in by_id else None


def fake_downloads(root):
    """An archive and an installer that a browser would have left, and a game in a folder."""
    program = b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HHI", 2, 62, 1) + bytes(40)
    for folder in ("downloads", "added", "ksa"):
        os.makedirs(os.path.join(root, folder))
    with tarfile.open(os.path.join(root, "downloads/Star_Garden_linux-x64_v1.2.tar.gz"), "w:gz") as archive:
        for name in ("StarGarden", "editor"):
            member = tarfile.TarInfo(f"StarGarden-1.2/{name}")
            member.size = len(program)
            archive.addfile(member, io.BytesIO(program))
    for name, data in (("downloads/setup_old_quest_2.0.exe", b"MZ" + bytes(3000)), ("downloads/notes.pdf", b"x"), ("ksa/KSA", program)):
        with open(os.path.join(root, name), "wb") as f:
            f.write(data)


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
    games, art = fake_library(root)
    own = lambda: {game["id"]: (game, cover) for game, _, cover in added.scan(set())}  # noqa: E731
    patch.multiple(library, games=lambda: games + [game for game, _ in own().values()],
                   artwork=lambda game, kind: own()[game][1] if game in own() else art(game, kind)).start()
    patch.object(added, "prepare_windows", lambda *_: time.sleep(1)).start()
    patch.object(archives, "MIN_FREE", 0).start()
    fake_downloads(root)
    patch.multiple(config, HOME=root, GAMES_DIR=root, PREVIEW_FILE=os.path.join(os.environ.get("COUCHLANE_ART") or root + "/art", "hero3.png")).start()
    records.set_favorite("steam-1005", True)
    os.makedirs(os.path.join(root, "captures"))
    for i in range(5):
        shutil.copy(os.path.join(os.environ.get("COUCHLANE_ART") or root + "/art", f"hero{i}.png"), os.path.join(root, f"captures/steam-{1000 + i * 5}_2026-12-2{i}_20-00-00.png"))
    # Not a real video: the pages are tested, not the decoder.
    os.makedirs(os.path.join(root, "captures/.posters"))
    video = "steam-1000_2026-12-25_20-00-00.mp4"
    with open(os.path.join(root, "captures", video), "wb") as f:
        f.write(bytes(4000))
    shutil.copy(os.path.join(root, "captures/steam-1005_2026-12-21_20-00-00.png"), os.path.join(root, f"captures/.posters/{video}.jpg"))
    now = int(time.time())
    for i, (game, message) in enumerate(((13, "Three hearts left. Can you do better?"), (20, ""), (27, ""))):
        path = os.path.join(root, f"moments/{i + 1:016}")
        os.makedirs(path)
        shutil.copy(os.path.join(os.environ.get("COUCHLANE_ART") or root + "/art", f"hero{game % 12}.png"), os.path.join(path, "picture.png"))
        config.write_json(os.path.join(path, "moment.json"), {
            "app": games[game]["id"], "name": games[game]["name"], "when": now - i * 50000, "message": message})
    with open(os.path.join(root, f"moments/{1:016}/clip.mp4"), "wb") as f:
        f.write(bytes(4000))
    shutil.copy(os.path.join(root, f"moments/{1:016}/clip.mp4"), os.path.join(root, f"moments/{1:016}/try.mp4"))
    patch.object(resume, "games", lambda: {games[0]["id"]}).start()
    patch.object(moments, "runner", lambda app: ["retroarch", app]).start()
    backups = [{"game": name, "backups": [{"id": f"backup-{i}", "when": int(time.time()) - i * 90000, "bytes": 40000} for i in range(3)]}
               for name in NAMES[:4]]
    patch.multiple(saves, status=lambda: {"available": True, "running": False, "finished": int(time.time()), "error": None,
                                          "games": 4, "bytes": 9}, backups=lambda: backups).start()
    patch.object(http_api, "read_volume", lambda: 80).start()
    patch.object(guests, "playing", lambda: 1).start()
    patch.object(guests, "players", lambda: (0, 0)).start()
    patch.object(microphone.Microphone, "play", lambda *_: None).start()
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
