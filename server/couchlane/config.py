"""Paths and settings shared by every part of the server.

Values are read from the environment once, at import. Tests patch the module
attributes, so other modules must access them as ``config.NAME``.
"""

import json
import os
import tempfile
from pathlib import Path


def accept_old_names(env):
    """The settings started with KYBER_ until version 2.1. A setting under its new name wins."""
    for name in ("ALLOWED_ORIGINS", "ALLOW_HTTP", "BASIC_AUTH", "CONTROL_PORT", "DISCOVERY", "DISCOVERY_PORT",
                 "DISPLAY_BACKEND", "ENCODER", "GAME_TOOLS", "GPU", "GRAB_BACKEND", "IDLE_MINUTES",
                 "MINIMUM_BITRATE", "PORT", "TLS_NAMES"):
        if f"KYBER_{name}" in env:
            env.setdefault(f"COUCHLANE_{name}", env[f"KYBER_{name}"])


accept_old_names(os.environ)

HOME = os.environ.get("COUCHLANE_HOME", "/home/gamer")
GAMES_DIR = os.environ.get("GAMES_DIR", "/games")
ETC_DIR = os.environ.get("COUCHLANE_ETC", "/etc/kyber")
RUN_DIR = os.environ.get("COUCHLANE_RUN", "/run/kyber")
HUB_DIR = os.environ.get("COUCHLANE_HUB_DIR", "/opt/kyber/hub")
SHARED_WEB_DIR = os.environ.get("COUCHLANE_SHARED_WEB_DIR", "/opt/kyber/shared")
GAMER = "gamer"

ROMS_DIR = os.environ.get("ROMS_DIR", os.path.join(GAMES_DIR, "roms"))
BIOS_DIR = os.environ.get("BIOS_DIR", os.path.join(GAMES_DIR, "bios"))
UPLOAD_DIR = os.environ.get("UPLOAD_TEMP_DIR", os.path.join(GAMES_DIR, ".kyber_uploads"))
KEY_DIRS = [
    os.path.join(HOME, ".local/share/eglantine/keys"),
    os.path.join(HOME, ".local/share/eden/keys"),
]
FIRMWARE_DIR = os.path.join(HOME, ".local/share/eden/nand/system/Contents/registered")

STREAM_PORT = int(os.environ.get("COUCHLANE_PORT", "8080"))
CONTROL_PORT = int(os.environ.get("COUCHLANE_CONTROL_PORT", "8081"))
DISCOVERY_PORT = int(os.environ.get("COUCHLANE_DISCOVERY_PORT", "8082"))
DISPLAY = os.environ.get("DISPLAY") or os.environ.get("DISPLAY_NUM") or ":20"

TLS_CERT = os.environ.get("TLS_CERT", os.path.join(ETC_DIR, "tls/cert.pem"))
TLS_KEY = os.environ.get("TLS_KEY", os.path.join(ETC_DIR, "tls/key.pem"))

CREDENTIALS_FILE = os.path.join(RUN_DIR, "credentials.json")
GPU_FILE = os.path.join(RUN_DIR, "gpu.json")
DISPLAY_FILE = os.path.join(RUN_DIR, "display.json")
PREVIEW_FILE = os.path.join(RUN_DIR, "preview.png")
SESSION_SOCKET = os.path.join(RUN_DIR, "session.sock")
XAUTHORITY = os.path.join(HOME, ".Xauthority")
LAUNCHERS_FILE = os.path.join(ETC_DIR, "launchers.json")


def env_flag(name, default=False):
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in ("1", "true", "yes", "on")


def version():
    for path in (Path(ETC_DIR, "version"), Path(__file__).resolve().parents[2] / "VERSION"):
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return "unknown"


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_atomic(path, data, mode=0o644, owner=None):
    """Replace ``path`` in one step, so a crash never leaves a truncated file."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".kyber-tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if owner:
            os.chown(tmp, *owner)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path, value, mode=0o644, owner=None):
    write_atomic(path, json.dumps(value, indent=2) + "\n", mode, owner)
