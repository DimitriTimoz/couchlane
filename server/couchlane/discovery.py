"""Answer the desktop client's search for servers on the local network."""

import json
import os
import socket
import threading

from . import config


def _serve():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", config.DISCOVERY_PORT))
    except OSError as e:
        print(f"[discovery] UDP port {config.DISCOVERY_PORT} is not available: {e}")
        return
    answer = json.dumps({
        "type": "kyber_server_announce",
        "name": os.environ.get("SERVER_NAME") or f"Couchlane ({socket.gethostname()})",
        "port": config.STREAM_PORT,
        "control_port": config.CONTROL_PORT,
        "version": config.version(),
    }).encode("utf-8")
    while True:
        try:
            data, address = sock.recvfrom(2048)
            # The probe must be at least a known word, and the answer stays small, so this
            # cannot be used to amplify traffic towards someone else.
            if b"KYBER_DISCOVER" in data.upper():
                sock.sendto(answer, address)
        except OSError as e:
            print(f"[discovery] {e}")


def start():
    if config.env_flag("COUCHLANE_DISCOVERY", True):
        threading.Thread(target=_serve, daemon=True, name="discovery").start()
