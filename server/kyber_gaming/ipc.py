"""Talk to the session manager over its Unix socket."""

import json
import socket

from . import config


class SessionUnavailable(Exception):
    pass


def request(action, **values):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(5)
            sock.connect(config.SESSION_SOCKET)
            sock.sendall(json.dumps({"action": action, **values}).encode("utf-8") + b"\n")
            data = b""
            while not data.endswith(b"\n"):
                block = sock.recv(65536)
                if not block:
                    break
                data += block
        return json.loads(data)
    except (OSError, ValueError) as e:
        raise SessionUnavailable(f"The session manager is not running: {e}") from e


def status():
    try:
        return request("status")
    except SessionUnavailable:
        return {"status": "error", "state": "unavailable", "app": None}
