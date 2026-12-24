"""Hand the inputs of the client to the X server. Runs as root, next to the X server.

Kyber creates a virtual keyboard and mouse with uinput. Xvnc does not read such devices, and
Xorg only finds them with the udev of the host. The console of the host also receives them:
what the player types ends up in its login prompt, and Ctrl+Alt+Del restarts it. So this takes
both devices exclusively and sends their events with the XTEST extension.

Virtual controllers are read by the games themselves, which only need permission."""

import fcntl
import grp
import os
import pwd
import re
import select
import stat
import struct
import threading
import time

from . import config

DEVICES = ("Kyber keyboard", "Kyber mouse")
SCAN_SECONDS = 0.5
EVIOCGRAB = 0x40044590
EVENT = struct.Struct("llHHi")
EV_KEY, EV_REL = 1, 2
# Event types of the X protocol.
KEY_PRESS, KEY_RELEASE, BUTTON_PRESS, BUTTON_RELEASE, MOTION = 2, 3, 4, 5, 6
REL_X, REL_Y, REL_HWHEEL, REL_WHEEL = 0, 1, 6, 8
BTN_LEFT = 0x110
BUTTONS = {0x110: 1, 0x112: 2, 0x111: 3, 0x113: 8, 0x114: 9}
WHEELS = {REL_WHEEL: (4, 5), REL_HWHEEL: (7, 6)}


def parse(text):
    """Yield (name, is virtual, handlers) from /proc/bus/input/devices."""
    for block in text.split("\n\n"):
        fields = dict(re.findall(r'^[NSH]: (Name|Sysfs|Handlers)="?(.*?)"?\s*$', block, re.M))
        if "Name" in fields and "Handlers" in fields:
            yield (fields["Name"], fields.get("Sysfs", "").startswith("/devices/virtual/"),
                   re.findall(r"\b(?:event|js)\d+", fields["Handlers"]))


class Pointer:
    """Sends events to the X server."""

    def __init__(self, name):
        # Imported here so that the unit tests run without python-xlib.
        from Xlib import display
        from Xlib.ext import xtest
        self.display, self.fake_input = display.Display(name), xtest.fake_input
        self.down = set()

    def send(self, kind, detail, x=0, y=0):
        self.fake_input(self.display, kind, detail, x=x, y=y)

    def press(self, code, down):
        if code in BUTTONS:
            self.send(BUTTON_PRESS if down else BUTTON_RELEASE, BUTTONS[code])
        elif code < BTN_LEFT and code + 8 <= 255:
            self.send(KEY_PRESS if down else KEY_RELEASE, code + 8)
        else:
            return
        (self.down.add if down else self.down.discard)(code)

    def handle(self, data):
        dx = dy = 0
        for _, _, kind, code, value in EVENT.iter_unpack(data[:len(data) // EVENT.size * EVENT.size]):
            if kind == EV_REL and code in (REL_X, REL_Y):
                dx, dy = (dx + value, dy) if code == REL_X else (dx, dy + value)
                continue
            # Movements go out together, but never after a later click.
            if (dx or dy) and kind in (EV_KEY, EV_REL):
                self.send(MOTION, 1, dx, dy)
                dx = dy = 0
            # Value 2 is a repeat, which the X server produces itself.
            if kind == EV_KEY and value in (0, 1):
                self.press(code, value)
            elif kind == EV_REL and code in WHEELS:
                button = WHEELS[code][0 if value > 0 else 1]
                for _ in range(min(abs(value), 20)):
                    self.send(BUTTON_PRESS, button)
                    self.send(BUTTON_RELEASE, button)
        if dx or dy:
            self.send(MOTION, 1, dx, dy)
        self.display.flush()

    def release(self):
        """Nothing stays pressed when the client disconnects."""
        for code in list(self.down):
            self.press(code, 0)
        self.display.flush()


def allow_player(node, uid, gids):
    """The group of a new node comes from the host and can be unknown in this container."""
    try:
        info = os.stat(node)
        if info.st_uid != uid and not (info.st_mode & stat.S_IRGRP and info.st_mode & stat.S_IWGRP
                                       and info.st_gid in gids):
            os.chown(node, uid, -1)
            os.chmod(node, info.st_mode & 0o777 | 0o600)
    except OSError:
        pass


class Bridge:
    def __init__(self, pointer):
        self.pointer = pointer
        self.taken = {}
        user = pwd.getpwnam(config.GAMER)
        self.uid = user.pw_uid
        self.gids = {g.gr_gid for g in grp.getgrall() if config.GAMER in g.gr_mem and g.gr_gid} | {user.pw_gid}

    def scan(self):
        try:
            with open("/proc/bus/input/devices", encoding="utf-8", errors="replace") as f:
                devices = list(parse(f.read()))
        except OSError:
            return
        wanted = set()
        for name, virtual, handlers in devices:
            if not virtual:
                continue
            if name in DEVICES:
                wanted |= {h for h in handlers if h.startswith("event")}
            elif any(h.startswith("js") for h in handlers) or "pad" in name.lower():
                for handler in handlers:
                    allow_player(f"/dev/input/{handler}", self.uid, self.gids)
        for handler in wanted - set(self.taken.values()):
            try:
                fd = os.open(f"/dev/input/{handler}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                fcntl.ioctl(fd, EVIOCGRAB, 1)
            except OSError:
                os.close(fd)
                continue
            self.taken[fd] = handler

    def drop(self, fd):
        os.close(fd)
        del self.taken[fd]
        self.pointer.release()

    def run(self):
        next_scan = 0
        while True:
            now = time.monotonic()
            if now >= next_scan:
                self.scan()
                next_scan = now + SCAN_SECONDS
            for fd in select.select(list(self.taken), [], [], max(0, next_scan - time.monotonic()))[0]:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except OSError:
                    self.drop(fd)
                else:
                    self.pointer.handle(data)

    def close(self):
        for fd in self.taken:
            os.close(fd)


def _serve():
    while True:
        bridge = None
        try:
            bridge = Bridge(Pointer(config.DISPLAY))
            bridge.run()
        except Exception as e:
            print(f"[inputs] {type(e).__name__}: {e}")
        finally:
            if bridge:
                bridge.close()
        time.sleep(1)


def start():
    threading.Thread(target=_serve, daemon=True, name="inputs").start()
