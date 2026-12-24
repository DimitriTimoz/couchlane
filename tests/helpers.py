"""Shared fixtures: every test works in its own temporary directory."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "server"))
# Tests must never touch the display of the machine. On macOS this would even start XQuartz.
os.environ["DISPLAY"] = ":4095"

from kyber_gaming import config  # noqa: E402

CREDENTIALS = {"user": "gamer", "password": "pässwörd-é", "token_key": "ab" * 32, "kiosk_token": "kiosk-secret"}


class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="kyber-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        paths = {
            "HOME": "home", "GAMES_DIR": "games", "ROMS_DIR": "games/roms", "BIOS_DIR": "games/bios",
            "UPLOAD_DIR": "games/.uploads", "RUN_DIR": "run", "ETC_DIR": "etc", "HUB_DIR": "hub",
            "SHARED_WEB_DIR": "shared", "FIRMWARE_DIR": "home/firmware",
            "CREDENTIALS_FILE": "run/credentials.json", "GPU_FILE": "run/gpu.json",
            "DISPLAY_FILE": "run/display.json", "SESSION_SOCKET": "run/session.sock", "PREVIEW_FILE": "run/preview.png",
            "LAUNCHERS_FILE": "etc/launchers.json", "TLS_CERT": "etc/tls/cert.pem", "TLS_KEY": "etc/tls/key.pem",
        }
        values = {name: os.path.join(self.root, path) for name, path in paths.items()}
        values["KEY_DIRS"] = [os.path.join(self.root, "home/keys")]
        patcher = patch.multiple(config, **values)
        patcher.start()
        self.addCleanup(patcher.stop)
        for path in ("home", "games/roms", "games/bios", "run", "etc/tls", "hub", "shared"):
            os.makedirs(os.path.join(self.root, path))
        self.owner = (os.getuid(), os.getgid())

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def write(self, relative, data=b"data"):
        path = self.path(relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def read(self, relative):
        with open(self.path(relative), "rb") as f:
            return f.read()
