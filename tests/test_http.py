"""The control API over real connections."""

import base64
import contextlib
import http.client
import io
import json
import os
import socket
import ssl
import threading
import time
import unittest
from unittest.mock import patch

from helpers import CREDENTIALS, SandboxTest
from couchlane import auth, config, http_api, ipc, tls

BASIC = {"Authorization": "Basic " + base64.b64encode(
    f"{CREDENTIALS['user']}:{CREDENTIALS['password']}".encode()).decode()}
KIOSK = {"Authorization": f"Kiosk {CREDENTIALS['kiosk_token']}"}
PROXY = {"X-Forwarded-For": "203.0.113.9"}


class HttpTest(SandboxTest):
    def setUp(self):
        super().setUp()
        self.write("etc/launchers.json", json.dumps({"items": [
            {"id": "shell", "name": "Shell", "command": "sh -c true"},
            {"id": "missing", "name": "Missing", "command": "not-a-real-program"},
            {"id": "../bad", "command": "sh"}]}))
        tls.ensure_certificate(self.owner)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(config.TLS_CERT, config.TLS_KEY)
        self.server = http_api.Server(("127.0.0.1", 0), auth.Authenticator(CREDENTIALS), context)
        self.port = self.server.server_address[1]
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, headers=None, secure=False):
        if secure:
            context = ssl._create_unverified_context()
            connection = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=5, context=context)
        else:
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        connection.request(method, path, data, headers or {})
        response = connection.getresponse()
        content = response.read()
        connection.close()
        with contextlib.suppress(ValueError):
            content = json.loads(content)
        return response.status, content, response.headers

    def raw(self, data):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(data)
            s.shutdown(socket.SHUT_WR)
            return b"".join(iter(lambda: s.recv(4096), b""))

    def test_every_route_needs_a_login(self):
        for (method, path), (_, needs_login) in http_api.ROUTES.items():
            if needs_login:
                for headers in ({}, PROXY, {**KIOSK, **PROXY}, {"X-Auth-User": "gamer"}):
                    self.server.auth.limiter = auth.RateLimiter()
                    with self.subTest(path, headers=headers):
                        self.assertEqual(self.call(method, path, {} if method == "POST" else None, headers)[0], 401)
        public = {p for (_, p), (_, needs) in http_api.ROUTES.items() if not needs}
        self.assertEqual(public, {"/api/health", "/api/auth/login", "/api/roms/download", "/api/captures/download",
                                  "/api/tls/fingerprint", "/api/shared", "/api/shared/file", "/api/shared/play",
                                  "/api/invited", "/api/invited/picture"})
        for method, path in (("GET", "/api/invited"), ("GET", "/api/invited/picture"), ("GET", "/api/shared"), ("GET", "/api/shared/file?kind=clip"), ("POST", "/api/shared/play")):
            for value in (None, "Moment", "Moment x.y", "Moment 0123456789abcdef.", "Bearer x"):
                self.server.auth.limiter = auth.RateLimiter()
                headers = {"Authorization": value} if value else {}
                with self.subTest(path, value=value):
                    self.assertEqual(self.call(method, path, {} if method == "POST" else None, headers)[0], 401)
        self.assertEqual(self.call("GET", "/api/roms/download?path=x")[0], 401)

    def test_microphone(self):
        played = []
        with patch.object(self.server.microphone, "play", lambda data, rate: played.append((data, rate))):
            for path, sound, code in (("?rate=44100", b"\0\1" * 480, 200), ("", b"\0\1", 200), ("?rate=1", b"\0\1", 400),
                                      ("?rate=x", b"\0\1", 400), ("", b"\0", 400)):
                with self.subTest(path, size=len(sound)):
                    self.assertEqual(self.call("POST", "/api/microphone" + path, sound, BASIC)[0], code)
            head = "\r\n".join(f"{k}: {v}" for k, v in {"Host": "x", "Content-Length": "400000", **BASIC}.items())
            self.assertIn(b" 400 ", self.raw(f"POST /api/microphone HTTP/1.1\r\n{head}\r\n\r\n".encode())[:20])
        self.assertEqual(played, [(b"\0\1" * 480, 44100), (b"\0\1", 48000)])

    def test_logins(self):
        for headers in (BASIC, KIOSK):
            for secure in (False, True):
                self.assertEqual(self.call("GET", "/api/auth/verify", headers=headers, secure=secure)[0], 200)
        query = f"/api/auth/verify?auth_user=gamer&auth_pass={CREDENTIALS['kiosk_token']}"
        self.assertEqual(self.call("GET", query)[0], 401)
        self.assertNotIn(CREDENTIALS["kiosk_token"], self.log.getvalue())

    def test_token_login(self):
        code, body, _ = self.call("POST", "/api/auth/login",
                                  {"user": "gamer", "password": CREDENTIALS["password"], "remember": True})
        self.assertEqual(code, 200)
        self.assertEqual(self.call("GET", "/api/auth/verify", headers={"Authorization": f"Bearer {body['token']}"})[0], 200)

    def test_password_guessing_is_slowed_down(self):
        codes = [self.call("POST", "/api/auth/login", {"user": "gamer", "password": str(i)}, PROXY)[0] for i in range(12)]
        self.assertEqual(codes, [401] * 10 + [429] * 2)
        self.assertEqual(self.call("GET", "/api/auth/verify", headers={**BASIC, **PROXY})[0], 429)
        self.assertEqual(self.call("GET", "/api/auth/verify", headers=BASIC)[0], 200)

    def test_cors_only_for_the_same_host(self):
        def allowed(origin, host="play.example.com:8081"):
            return self.call("OPTIONS", "/api/session", headers={"Origin": origin, "Host": host})[2].get(
                "Access-Control-Allow-Origin")
        self.assertEqual(allowed("https://play.example.com:8080"), "https://play.example.com:8080")
        self.assertEqual(allowed("tauri://localhost"), "tauri://localhost")
        for bad in ("https://evil.example", "null", "https://play.example.com.evil.example", "https://[bad"):
            self.assertIsNone(allowed(bad), bad)

    def test_plain_http_is_local_only(self):
        with patch.object(auth, "is_loopback", return_value=False):
            self.assertEqual(self.call("GET", "/api/auth/verify", headers=BASIC)[0], 403)
            self.assertEqual(self.call("GET", "/api/auth/verify", headers=BASIC, secure=True)[0], 200)

    def test_malformed_requests_get_an_answer(self):
        self.assertIn(b"400", self.raw(b"\x01garbage\r\n\r\n"))
        self.assertIn(b"400", self.raw(b"GET / HTTP/1.1 extra words\r\n\r\n"))
        self.assertEqual(self.call("POST", "/api/session", b"{bad", BASIC)[0], 400)
        self.assertEqual(self.call("POST", "/api/session", b"[]", BASIC)[0], 400)
        self.assertEqual(self.call("GET", "/api/nope", headers=BASIC)[0], 404)
        self.assertEqual(self.call("GET", "/api/volume", headers=BASIC)[0], 405)
        self.assertEqual(self.call("POST", "/api/resize", {"width": "abc"}, BASIC)[0], 400)

    def test_launcher(self):
        with patch.object(ipc, "request", return_value={"status": "ok"}) as request:
            for app, code in (("shell", 200), ("missing", 409), ("../bad", 404), (None, 404), (["shell"], 404)):
                self.assertEqual(self.call("POST", "/api/session", {"action": "launch", "app": app}, BASIC)[0], code)
            request.assert_called_once_with("launch", app="shell", restart=False)
        self.assertEqual(self.call("POST", "/api/session", {"action": "hub"}, BASIC)[0], 503)

    def test_library(self):
        from couchlane import library, records
        picture = self.write("home/cover.jpg", b"\xff\xd8picture")
        game = {"id": "steam-70", "store": "steam", "name": "Half-Life", "size": 5, "last_played": 9, "seconds": 60,
                "installed": True, "progress": None, "cover": True, "hero": False, "launcher": "steam"}
        records.add_activity("steam-70", 50, 100)
        records.add_activity("steam-70", 60, 20)
        with patch.object(library, "games", return_value=[game]), \
                patch.object(library, "artwork", side_effect=lambda i, k: picture if (i, k) == ("steam-70", "cover") else None):
            code, body, _ = self.call("POST", "/api/library/favorite", {"id": "steam-70", "favorite": True}, BASIC)
            self.assertEqual((code, body["favorites"]), (200, ["steam-70"]))
            self.assertEqual(self.call("POST", "/api/library/favorite", {"id": "../x", "favorite": True}, BASIC)[0], 404)
            body = self.call("GET", "/api/library", headers=BASIC)[1]
            self.assertEqual([(g["seconds"], g["last_played"], g["favorite"]) for g in body["games"]], [(120, 60, True)])
            self.assertGreater(body["disk"]["total"], 0)
            self.assertEqual((body["games"][0]["hidden"], body["games"][0]["collections"]), (False, []))
            self.assertEqual(self.call("POST", "/api/library/hidden", {"id": "steam-70", "hidden": True}, BASIC)[0], 200)
            for name, code in (("  Co-op  nights ", 200), ("CO-OP NIGHTS", 200), ("", 400), ("x" * 41, 400), (["x"], 400), ("a\x00b", 400)):
                self.assertEqual(self.call("POST", "/api/library/collection", {"id": "steam-70", "name": name, "member": True}, BASIC)[0], code)
            game = self.call("GET", "/api/library", headers=BASIC)[1]["games"][0]
            self.assertEqual((game["hidden"], game["collections"]), (True, ["Co-op nights"]))
            self.call("POST", "/api/library/collection", {"id": "steam-70", "name": "Co-op nights", "member": False}, BASIC)
            self.assertEqual(records.collections(), {})
            self.assertEqual(self.call("POST", "/api/library/hidden", {"id": "steam-71", "hidden": True}, BASIC)[0], 404)
            self.assertEqual(game["performance"], {"fps": 0, "overlay": False})
            for values, code in (({"fps": 40}, 200), ({"overlay": True}, 200), ({"fps": 41}, 400), ({"fps": True}, 400),
                                 ({"fps": "30"}, 400), ({"overlay": 1}, 400), ({"id": "steam-71"}, 404)):
                self.assertEqual(self.call("POST", "/api/library/performance", {"id": "steam-70", **values}, BASIC)[0], code, values)
            self.assertEqual(records.performance("steam-70"), {"fps": 40, "overlay": True})
            code, data, headers = self.call("GET", "/api/library/art?id=steam-70&kind=cover", headers=BASIC)
            self.assertEqual((code, data, headers["Content-Type"]), (200, b"\xff\xd8picture", "image/jpeg"))
            again = {**BASIC, "If-None-Match": headers["ETag"]}
            self.assertEqual(self.call("GET", "/api/library/art?id=steam-70&kind=cover", headers=again)[0], 304)
            self.assertEqual(self.call("GET", "/api/library/art?id=steam-70&kind=hero", headers=BASIC)[0], 404)
            with patch.object(ipc, "request", return_value={"status": "ok"}) as request:
                self.assertEqual(self.call("POST", "/api/session", {"action": "launch", "app": "steam-70"}, BASIC)[0], 200)
                request.assert_called_once_with("launch", app="steam-70", restart=False)

    def test_settings(self):
        self.assertEqual(self.call("GET", "/api/settings", headers=BASIC)[1]["idle_minutes"], 0)
        body = self.call("POST", "/api/settings", {"idle_minutes": 30, "pause": True}, BASIC)[1]
        self.assertEqual((body["idle_minutes"], body["pause"]), (30, True))
        for wrong in ({"idle_minutes": 7}, {"idle_minutes": True}, {"pause": 1}, {"other": True}):
            self.assertEqual(self.call("POST", "/api/settings", wrong, BASIC)[0], 400, wrong)
        self.assertTrue(self.call("GET", "/api/settings", headers=BASIC)[1]["pause"])

    def test_saves(self):
        from couchlane import saves
        state = {"available": True, "running": False, "finished": 0, "error": None, "games": 0, "bytes": 0}
        with patch.object(saves, "status", return_value=state), patch.object(saves, "backups", return_value=[]), \
                patch.object(saves, "start_backup", return_value=False), \
                patch.object(saves, "restore", side_effect=saves.SavesError("Backup not found", 404)):
            self.assertEqual(self.call("GET", "/api/saves", headers=BASIC)[1]["saves"], [])
            self.assertEqual(self.call("POST", "/api/saves/backup", {}, BASIC)[0], 409)
            self.assertEqual(self.call("POST", "/api/saves/restore", {"game": "a", "id": "b"}, BASIC)[0], 404)
            with patch.object(ipc, "status", return_value={"state": "running", "app": "steam"}):
                self.assertEqual(self.call("POST", "/api/saves/restore", {"game": "a", "id": "b"}, BASIC)[0], 409)

    def test_backup_after_each_application(self):
        from couchlane import records, saves

        class Done(Exception):
            pass

        def run():
            states = [{"state": "running", "app": a} for a in (None, "one", "one", "two")]
            states += [{"state": "unavailable", "app": None}, {"state": "idle", "app": None}]
            with patch.object(ipc, "status", side_effect=[*states, Done]), \
                    patch.object(saves, "start_backup") as start, self.assertRaises(Done):
                http_api.watch_sessions(0)
            return start.call_count
        self.assertEqual(run(), 2)
        records.change_settings({"backup": False})
        self.assertEqual(run(), 0)

    def test_captures(self):
        from couchlane import pictures
        self.write("games/captures/steam-70_2026-12-25_10-00-00.png", pictures.png(1, 1, [b"\0\0\0"]))
        self.write("games/captures/notes.txt")
        found = self.call("GET", "/api/captures", headers=BASIC)[1]["captures"]
        self.assertEqual([(c["name"], c["app"]) for c in found], [("steam-70_2026-12-25_10-00-00.png", "steam-70")])
        name = found[0]["name"]
        self.assertEqual(self.call("GET", f"/api/captures/file?name={name}", headers=BASIC)[2]["Content-Type"], "image/png")
        url = self.call("POST", "/api/captures/ticket", {"name": name}, BASIC)[1]["url"]
        self.assertEqual(self.call("GET", url)[0], 200)
        self.assertEqual(self.call("GET", url.replace("captures", "roms"))[0], 404)
        for wrong in ("notes.txt", "../../home/x.png", "", None):
            self.assertEqual(self.call("POST", "/api/captures/delete", {"name": wrong}, BASIC)[0], 404, wrong)
        self.assertEqual(self.call("POST", "/api/captures/delete", {"name": name}, BASIC)[0], 200)
        self.assertEqual(self.call("GET", "/api/captures", headers=BASIC)[1]["captures"], [])

    def test_videos(self):
        name = "steam-70_2026-12-25_10-00-00.mp4"
        self.write(f"games/captures/{name}", b"0123456789")
        self.write("games/captures/.steam-70_2026-12-25_10-00-01.mp4.part", b"unfinished")
        self.assertTrue(self.call("GET", "/api/captures", headers=BASIC)[1]["captures"][0]["video"])
        self.assertEqual(self.call("GET", f"/api/captures/file?name={name}&poster=1", headers=BASIC)[0], 404)
        self.write(f"games/captures/.posters/{name}.jpg", b"\xff\xd8picture")
        self.assertEqual(self.call("GET", f"/api/captures/file?name={name}&poster=1", headers=BASIC)[2]["Content-Type"], "image/jpeg")
        url = self.call("POST", "/api/captures/ticket", {"name": name}, BASIC)[1]["url"]
        code, _, headers = self.call("GET", url, headers={"Range": "bytes=4-"})[:3]
        self.assertEqual((code, headers["Content-Type"], headers["Content-Range"]), (206, "video/mp4", "bytes 4-9/10"))
        self.assertEqual(self.call("POST", "/api/captures/delete", {"name": name}, BASIC)[0], 200)
        self.assertEqual(os.listdir(os.path.join(self.root, "games/captures/.posters")), [])

    @patch.object(http_api.guests, "players", return_value=(0, 0))
    def test_a_shared_moment(self, players):
        moment = "0123456789abcdef"
        self.write(f"games/moments/{moment}/moment.json", json.dumps({"app": "rom-1", "name": "Game", "when": 5}))
        self.write(f"games/moments/{moment}/clip.mp4", b"video")
        other = "f" * 16
        self.write(f"games/moments/{other}/moment.json", json.dumps({"app": "rom-1"}))
        self.assertEqual(self.call("GET", "/api/moments", headers=BASIC)[1]["moments"][0]["name"], "Game")
        key = self.call("POST", "/api/moments/share", {"id": moment, "active": True, "message": " Beat \n this "}, BASIC)[1]["key"]
        link = {"Authorization": f"Moment {key}"}
        status, info, _ = self.call("GET", "/api/shared", headers=link)
        self.assertEqual((status, info["name"], info["clip"], info["message"]), (200, "Game", True, "Beat this"))
        ticket = self.call("POST", "/api/moments/ticket", {"id": moment}, BASIC)[1]["url"]
        for address in (info["video"], ticket):
            self.assertEqual(self.call("GET", address)[1], b"video")
        self.assertNotIn("secret", json.dumps(info))
        self.assertEqual(self.call("GET", "/api/shared/file?kind=clip", headers=link)[1], b"video")
        self.write(f"games/moments/{moment}/try.mp4", b"friend")
        for kind in ("state", "try"):
            self.assertEqual(self.call("GET", f"/api/shared/file?kind={kind}", headers=link)[0], 404)
        ticket = self.call("POST", "/api/moments/ticket", {"id": moment, "try": True}, BASIC)[1]["url"]
        self.assertEqual(self.call("GET", ticket)[1], b"friend")
        self.assertEqual(self.call("GET", "/api/shared", headers={"Authorization": f"Moment {other}.{key[17:]}"})[0], 401)
        for path in ("/api/moments", "/api/session", f"/api/moments/file?id={moment}&kind=clip"):
            self.assertEqual(self.call("GET", path, headers=link)[0], 401, path)
        # The friend is invited only while the moment is played.
        for reply, code in (({"status": "error", "error": "Somebody is playing"}, 409),
                            ({"status": "ok", "state": "idle"}, 409), ({"status": "ok", "state": "starting"}, 200)):
            # Left over from another evening.
            old = self.call("POST", "/api/guests", {"active": True}, BASIC)[1]["token"]
            with patch.object(ipc, "request", return_value=reply) as request, patch.object(ipc, "status", return_value={"state": "idle"}):
                status, body, _ = self.call("POST", "/api/shared/play", {}, link)
            self.assertNotEqual(body.get("token"), old)
            self.assertEqual((status, os.path.exists(self.path("run/invitation"))), (code, code == 200))
            request.assert_called_once_with("play-moment", id=moment, friend=True)
        self.assertEqual(self.call("GET", "/api/session", headers={"Authorization": f"Bearer {body['token']}"})[0], 401)
        with patch.object(ipc, "status", return_value={"state": "idle"}):
            players.return_value = (1, 0)
            self.assertEqual(self.call("POST", "/api/shared/play", {}, link)[0], 409, "somebody is in the hub")
            players.return_value = (0, 0)
        for playing, code in ((None, 409), ({"id": other, "friend": True}, 409), ({"id": moment, "friend": False}, 409),
                              ({"id": moment, "friend": True}, 200)):
            with self.subTest(playing=playing), patch.object(ipc, "status", return_value={"moment": {"playing": playing}}):
                self.assertEqual(self.call("POST", "/api/shared/play", {}, link)[0], code)
        for playing, stopped in (({"id": other, "friend": True}, 0), ({"id": moment, "friend": False}, 0), ({"id": moment, "friend": True}, 1)):
            with self.subTest(playing=playing), patch.object(ipc, "status", return_value={"moment": {"playing": playing}}), \
                    patch.object(ipc, "request") as request:
                self.call("POST", "/api/moments/share", {"id": moment, "active": False}, BASIC)
                self.assertEqual(request.call_count, stopped)
        self.assertEqual(self.call("GET", "/api/shared", headers=link)[0], 401)

    @patch.object(http_api.guests, "players", return_value=(0, 0))
    def test_two_friends_click_at_the_same_time(self, _):
        moment, state, answers = "0123456789abcdef", {"state": "idle"}, []
        self.write(f"games/moments/{moment}/moment.json", json.dumps({"app": "rom-1", "secret": "s"}))

        def start(*_, **__):
            time.sleep(0.2)
            state.update(state="starting", moment={"playing": {"id": moment, "friend": True}})
            return {"status": "ok", "state": "starting"}

        def click():
            answers.append(self.call("POST", "/api/shared/play", {}, {"Authorization": f"Moment {moment}.s"})[:2])
        with patch.object(ipc, "request", side_effect=start) as request, patch.object(ipc, "status", side_effect=lambda: dict(state)):
            friends = [threading.Thread(target=click) for _ in range(2)]
            for friend in friends:
                friend.start()
            for friend in friends:
                friend.join()
        self.assertEqual([code for code, _ in answers], [200, 200])
        self.assertEqual(answers[0][1]["token"], answers[1][1]["token"])
        self.assertEqual(request.call_count, 1)

    @patch.object(http_api.guests, "playing", return_value=0)
    def test_a_guest_sees_which_game_it_is(self, _):
        token = self.call("POST", "/api/guests", {"active": True}, BASIC)[1]["token"]
        guest = {"Authorization": f"Bearer {token}"}
        picture = self.write("hero.png", b"\x89PNG")
        with patch.object(http_api.library, "games", return_value=[{"id": "steam-1", "name": "Game"}]), \
                patch.object(http_api.library, "artwork", lambda game, kind: picture if (game, kind) == ("steam-1", "hero") else None):
            for app, name, code in (("steam-1", "Game", 200), (None, None, 404), ("moment-x", None, 404)):
                with self.subTest(app=app), patch.object(ipc, "status", return_value={"app": app}):
                    self.assertEqual(self.call("GET", "/api/invited", headers=guest)[1]["name"], name)
                    self.assertEqual(self.call("GET", "/api/invited/picture", headers=guest)[0], code)
        later = time.time() + http_api.guests.OPEN_SECONDS + 60
        with patch.object(http_api.guests.time, "time", lambda: later), patch.object(ipc, "status", return_value={}):
            self.assertEqual(self.call("GET", "/api/invited", headers=guest)[0], 200, "the link was opened in time")
        login = self.call("POST", "/api/auth/login", {"user": CREDENTIALS["user"], "password": CREDENTIALS["password"]})[1]["token"]
        self.assertEqual(self.call("GET", "/api/invited", headers={"Authorization": f"Bearer {login}"})[0], 401)
        self.call("POST", "/api/guests", {"active": False}, BASIC)
        self.assertEqual(self.call("GET", "/api/invited", headers=guest)[0], 401)

    def test_upload_and_download(self):
        path = ("/api/roms/upload_chunk?upload_id=a1&filename=Pok%C3%A9mon%20%5B1%5D.nsp&target_path=eglantine/games"
                "&chunk_index=0&total_chunks=1&total_size=5&chunk_offset=0")
        self.assertEqual(self.call("POST", path, b"hello", BASIC)[1]["status"], "completed")
        code, body, _ = self.call("POST", "/api/roms/download_ticket", {"path": "eglantine/games/Pokémon [1].nsp"}, BASIC)
        self.assertEqual(code, 200)
        code, content, headers = self.call("GET", body["url"])
        self.assertEqual((code, content), (200, b"hello"))
        self.assertIn("Pok%C3%A9mon", headers["Content-Disposition"])
        code, content, headers = self.call("GET", body["url"], headers={"Range": "bytes=2-"})
        self.assertEqual((code, content, headers["Content-Range"]), (206, b"llo", "bytes 2-4/5"))
        self.assertEqual(self.call("GET", body["url"][:-3])[0], 401)
        self.assertNotIn("ticket=", self.log.getvalue())

    def test_static_files(self):
        self.write("hub/index.html", b"<title>Hub</title>")
        self.assertEqual(self.call("GET", "/hub/")[:2], (200, b"<title>Hub</title>"))
        for bad in ("/hub/../etc/tls/key.pem", "/hub/%2e%2e/etc/tls/key.pem", "/shared/../../etc/passwd", "/hub/nope"):
            self.assertEqual(self.call("GET", bad)[0], 404)

    def test_health(self):
        self.assertEqual(self.call("GET", "/api/health")[0], 503)
        self.write("run/display.json", b'{"backend": "dummy"}')
        with patch.object(ipc, "status", return_value={"state": "idle"}), \
                patch.object(http_api.os.path, "exists", return_value=True), \
                patch.object(config, "STREAM_PORT", self.port):
            self.assertEqual(self.call("GET", "/api/health")[1]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
