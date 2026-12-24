"""The control API over real connections."""

import base64
import contextlib
import http.client
import io
import json
import socket
import ssl
import threading
import unittest
from unittest.mock import patch

from helpers import CREDENTIALS, SandboxTest
from kyber_gaming import auth, config, http_api, ipc, tls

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
        self.assertEqual(public, {"/api/health", "/api/auth/login", "/api/roms/download", "/api/tls/fingerprint"})
        self.assertEqual(self.call("GET", "/api/roms/download?path=x")[0], 401)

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
