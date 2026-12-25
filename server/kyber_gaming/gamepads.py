"""Open the menu with a controller: hold Guide, or Select and Start.

A short press of Guide stays with the application: Steam uses it for its own overlay.

The native client has no menu of its own, so without this a player who only has a
controller could not go back to the hub."""

import os
import re
import time

try:
    import fcntl
except ImportError:  # Not on Linux.
    fcntl = None

HOLD_SECONDS = 1.2
GUIDE_SECONDS = 0.45
RESCAN_SECONDS = 3
BTN_SELECT, BTN_START, BTN_MODE = 0x13A, 0x13B, 0x13C
KEY_BYTES = 96
EVIOCGKEY = (2 << 30) | (KEY_BYTES << 16) | (ord("E") << 8) | 0x18


def find(text):
    """Event devices of the controllers listed in /proc/bus/input/devices."""
    found = []
    for block in text.split("\n\n"):
        handlers = re.search(r"^H: Handlers=(.*)$", block, re.M)
        keys = re.search(r"^B: KEY=([0-9a-f ]+)$", block, re.M)
        if not handlers or not keys:
            continue
        # 64-bit words in hexadecimal, the highest first.
        bits = 0
        for word in keys[1].split():
            bits = bits << 64 | int(word, 16)
        if bits >> BTN_SELECT & 1 and bits >> BTN_START & 1:
            found += re.findall(r"\bevent\d+", handlers[1])
    return found


def names():
    """Event devices of the controllers that are connected."""
    try:
        with open("/proc/bus/input/devices", encoding="utf-8", errors="replace") as f:
            return set(find(f.read()))
    except OSError:
        return set()


def is_down(keys, code):
    return bool(keys[code // 8] >> (code % 8) & 1)


class HomeCombo:
    def __init__(self):
        self.devices = {}
        self.scanned = None
        self.since = None

    def scan(self, now):
        if self.scanned is not None and now - self.scanned < RESCAN_SECONDS:
            return
        self.scanned = now
        found = names()
        for name in set(self.devices) - found:
            os.close(self.devices.pop(name))
        for name in found - set(self.devices):
            try:
                self.devices[name] = os.open(f"/dev/input/{name}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                pass

    def pressed(self):
        """Seconds the buttons that are down have to be held, or 0."""
        for name, fd in list(self.devices.items()):
            keys = bytearray(KEY_BYTES)
            try:
                fcntl.ioctl(fd, EVIOCGKEY, keys)
            except OSError:
                # Unplugged. The number can belong to another device later.
                os.close(self.devices.pop(name))
                continue
            if is_down(keys, BTN_MODE):
                return GUIDE_SECONDS
            if is_down(keys, BTN_SELECT) and is_down(keys, BTN_START):
                return HOLD_SECONDS
        return 0

    def triggered(self, now=None):
        """True once, when the buttons have been held long enough."""
        now = time.monotonic() if now is None else now
        self.scan(now)
        needed = self.pressed()
        if not needed:
            self.since = None
        elif self.since is None:
            self.since = now
        elif self.since >= 0 and now - self.since >= needed:
            self.since = -1
            return True
        return False
