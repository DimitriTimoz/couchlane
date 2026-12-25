"""Use a controller as a mouse, for windows made without controllers in mind.

Steam asks how to start a game, publishers open their own launcher, and a browser is a
browser: a player on a sofa has no other way to answer. The controllers are taken
exclusively meanwhile, so that no program receives the same button twice."""

import fcntl
import os
import select
import struct
import threading
import time

from . import config, gamepads

EVIOCGRAB, EVIOCGABS = 0x40044590, 0x80184540
EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS = 1, 3
LEFT_X, LEFT_Y, RIGHT_X, RIGHT_Y, HAT_X, HAT_Y = 0, 1, 3, 4, 0x10, 0x11
STICKS = (LEFT_X, LEFT_Y, RIGHT_X, RIGHT_Y)
KEY_PRESS, KEY_RELEASE, BUTTON_PRESS, BUTTON_RELEASE, MOTION = 2, 3, 4, 5, 6
ESCAPE, TAB, ENTER, SHIFT, UP, LEFT, RIGHT, DOWN = 9, 23, 36, 50, 111, 113, 114, 116

# Buttons of the controller: A, X, B, Y, LB and RB.
CLICKS = {0x130: 1, 0x133: 3}
KEYS = {0x131: (ESCAPE,), 0x134: (ENTER,), 0x136: (SHIFT, TAB), 0x137: (TAB,)}
ARROWS = {(HAT_X, -1): LEFT, (HAT_X, 1): RIGHT, (HAT_Y, -1): UP, (HAT_Y, 1): DOWN}

DEAD_ZONE = 0.18
# Heights of the screen per second, and steps of the wheel per second.
SPEED, SCROLL = 1.3, 14
TICK = 1 / 120
SCAN_SECONDS = 1
REST_SECONDS = 1
HIDE_SECONDS = 4


def curve(x, y):
    """Slow near the center to aim, fast at the edge to cross the screen."""
    length = min(1.0, (x * x + y * y) ** 0.5)
    if length < DEAD_ZONE:
        return 0.0, 0.0
    strength = ((length - DEAD_ZONE) / (1 - DEAD_ZONE)) ** 2 / length
    return x * strength, y * strength


class Actions:
    """Turns the events of one controller into clicks, keys and movements."""

    def __init__(self, send):
        self.send = send
        self.axes = dict.fromkeys((*STICKS, HAT_X, HAT_Y), 0.0)
        self.held = {}
        self.rest = [0.0, 0.0, 0.0]

    def _hold(self, source, down, events):
        """``events`` are (press, release, detail). They are undone in the opposite order."""
        if down and source not in self.held:
            self.held[source] = events
            for press, _, detail in events:
                self.send(press, detail)
        elif not down:
            for _, release, detail in reversed(self.held.pop(source, ())):
                self.send(release, detail)

    def button(self, code, down):
        if code in CLICKS:
            self._hold(code, down, [(BUTTON_PRESS, BUTTON_RELEASE, CLICKS[code])])
        elif code in KEYS:
            self._hold(code, down, [(KEY_PRESS, KEY_RELEASE, key) for key in KEYS[code]])
        else:
            return False
        return True

    def axis(self, code, value):
        """``value`` goes from -1 to 1."""
        if code not in self.axes:
            return
        self.axes[code] = value
        if code in (HAT_X, HAT_Y):
            for side in (-1, 1):
                self._hold((code, side), round(value) == side, [(KEY_PRESS, KEY_RELEASE, ARROWS[code, side])])

    @property
    def moving(self):
        return any(curve(self.axes[x], self.axes[y]) != (0, 0) for x, y in ((LEFT_X, LEFT_Y), (RIGHT_X, RIGHT_Y)))

    def step(self, seconds, height):
        """Pixels to move in this step. Also turns the wheel."""
        x, y = curve(self.axes[LEFT_X], self.axes[LEFT_Y])
        wheel = curve(0, self.axes[RIGHT_Y])[1]
        for i, amount in enumerate((x * SPEED * height, y * SPEED * height, wheel * SCROLL)):
            self.rest[i] = self.rest[i] + amount * seconds if amount else 0.0
        whole = [int(value) for value in self.rest]
        self.rest = [value - done for value, done in zip(self.rest, whole)]
        for _ in range(abs(whole[2])):
            self.send(BUTTON_PRESS, 5 if whole[2] > 0 else 4)
            self.send(BUTTON_RELEASE, 5 if whole[2] > 0 else 4)
        return whole[0], whole[1]

    def release(self):
        for source in list(self.held):
            self._hold(source, False, ())


class Controller:
    """One device, taken while nothing on it is pressed.

    Taking or giving it back in the middle of a press would leave the button stuck for the
    program that only saw half of it."""

    def __init__(self, name, send):
        self.fd = os.open(f"/dev/input/{name}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.actions = Actions(send)
        self.taken = False
        self.since = None

    def _axis(self, code):
        """Value, lowest and highest. All zero for an axis that this controller does not have."""
        try:
            return struct.unpack("6i", fcntl.ioctl(self.fd, EVIOCGABS + code, bytes(24)))[:3]
        except OSError:
            return 0, 0, 0

    def scale(self, code, value):
        _, low, high = self._axis(code)
        return max(-1.0, min(1.0, 2 * (value - low) / (high - low) - 1)) if high > low else 0.0

    def ready(self, now):
        keys = bytearray(gamepads.KEY_BYTES)
        fcntl.ioctl(self.fd, gamepads.EVIOCGKEY, keys)
        # Controllers have their buttons from 0x120 on.
        if any(keys[0x120 // 8:0x140 // 8]):
            self.since = None
            return False
        self.since = self.since if self.since is not None else now
        # A worn stick never comes back to the center.
        return now - self.since > REST_SECONDS or all(
            abs(self.scale(code, self._axis(code)[0])) < 0.3 for code in self.actions.axes)

    def take(self):
        fcntl.ioctl(self.fd, EVIOCGRAB, 1)
        self.read()
        for code in STICKS:
            self.actions.axis(code, self.scale(code, self._axis(code)[0]))
        self.taken, self.since = True, None

    def read(self):
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return []
        return [event[2:] for event in EVENT.iter_unpack(data[:len(data) // EVENT.size * EVENT.size])]

    def handle(self):
        """Return whether the player did something."""
        used = False
        for kind, code, value in self.read():
            if kind == EV_KEY and value in (0, 1):
                used |= self.actions.button(code, bool(value))
            elif kind == EV_ABS:
                self.actions.axis(code, self.scale(code, value))
                used |= code in (HAT_X, HAT_Y)
        return used

    def close(self):
        os.close(self.fd)


class Screen:
    """Sends events to the X server, and draws the pointer.

    The stream has no pointer: each client draws its own, where its own mouse is."""

    def __init__(self):
        # Imported here so that the unit tests run without python-xlib.
        from Xlib import display
        from Xlib.ext import xtest
        self.display, self.fake_input = display.Display(config.DISPLAY), xtest.fake_input
        self.root = self.display.screen().root
        self.arrow = None
        self.visible = False
        self.until = 0.0

    def size(self):
        box = self.root.get_geometry()
        return box.width, box.height

    def send(self, kind, detail):
        self.fake_input(self.display, kind, detail)

    def _draw(self, height):
        from Xlib import X
        from Xlib.ext import shape
        unit = max(1.0, height / 1080) * 1.3
        points = [(round((x + 2) * unit), round((y + 2) * unit)) for x, y in (
            (0, 0), (0, 17), (4, 13.4), (6.7, 19.6), (9.3, 18.5), (6.7, 12.5), (12, 12))]
        width, tall = round(17 * unit), round(25 * unit)
        screen = self.display.screen()
        picture = self.root.create_pixmap(width, tall, screen.root_depth)
        pen = picture.create_gc(foreground=screen.black_pixel)
        picture.fill_rectangle(pen, 0, 0, width, tall)
        pen.change(foreground=screen.white_pixel)
        picture.fill_poly(pen, X.Complex, X.CoordModeOrigin, points)
        mask = self.root.create_pixmap(width, tall, 1)
        pen = mask.create_gc(foreground=0, line_width=round(3 * unit), join_style=X.JoinRound)
        mask.fill_rectangle(pen, 0, 0, width, tall)
        pen.change(foreground=1)
        mask.fill_poly(pen, X.Complex, X.CoordModeOrigin, points)
        mask.poly_line(pen, X.CoordModeOrigin, [*points, points[0]])
        self.hot = points[0]
        self.arrow = self.root.create_window(0, 0, width, tall, 0, screen.root_depth, X.InputOutput, X.CopyFromParent,
                                             background_pixmap=picture, override_redirect=True)
        self.arrow.set_wm_class("kyber-pointer", "kyber-pointer")
        self.arrow.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, mask)
        # Clicks go to the window below.
        self.arrow.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, [])

    def show(self, now, dx=0, dy=0):
        from Xlib import X
        width, height = self.size()
        at = self.root.query_pointer()
        x, y = max(0, min(width - 1, at.root_x + dx)), max(0, min(height - 1, at.root_y + dy))
        if dx or dy:
            self.fake_input(self.display, MOTION, 0, x=x, y=y)
        if not self.visible:
            self.hide()
            self._draw(height)
            self.arrow.map()
            self.visible = True
        self.arrow.configure(x=x - self.hot[0], y=y - self.hot[1], stack_mode=X.Above)
        self.until = now + HIDE_SECONDS

    def hide(self):
        """The next one is drawn again, for the size of the screen at that time."""
        if self.arrow:
            self.arrow.destroy()
        self.arrow, self.visible = None, False

    def close(self):
        self.display.close()


class PadMouse:
    """Runs in its own thread. The session manager only says when it is wanted."""

    def __init__(self):
        self.wanted = threading.Event()
        self.controllers = {}
        self.scanned = 0.0

    def start(self):
        threading.Thread(target=self._serve, daemon=True, name="pad-mouse").start()

    def enable(self, wanted):
        if wanted != self.wanted.is_set():
            (self.wanted.set if wanted else self.wanted.clear)()

    def _serve(self):
        while True:
            self.wanted.wait()
            screen = None
            try:
                screen = Screen()
                self._run(screen)
            except Exception as e:
                print(f"[mouse] {type(e).__name__}: {e}")
                time.sleep(1)
            finally:
                for name in list(self.controllers):
                    self._drop(name)
                if screen:
                    try:
                        screen.close()
                    except Exception as e:
                        print(f"[mouse] {type(e).__name__}: {e}")

    def _drop(self, name):
        controller = self.controllers.pop(name)
        try:
            controller.actions.release()
        finally:
            controller.close()

    def _scan(self, now, send):
        if now - self.scanned < SCAN_SECONDS:
            return
        self.scanned = now
        for name in gamepads.names() - set(self.controllers):
            try:
                self.controllers[name] = Controller(name, send)
            except OSError:
                pass

    def _run(self, screen):
        self.scanned, before = 0.0, time.monotonic()
        while self.wanted.is_set() or self.controllers:
            wanted, now = self.wanted.is_set(), time.monotonic()
            if wanted:
                self._scan(now, screen.send)
            elif screen.visible:
                screen.hide()
            dx = dy = 0
            used = False
            for name, controller in list(self.controllers.items()):
                try:
                    if not wanted:
                        controller.actions.release()
                        if not controller.taken or controller.ready(now):
                            self._drop(name)
                    elif not controller.taken:
                        if controller.ready(now):
                            controller.take()
                    else:
                        used |= controller.handle()
                        if controller.actions.moving:
                            step = controller.actions.step(min(0.05, now - before), screen.size()[1])
                            dx, dy, used = dx + step[0], dy + step[1], True
                except OSError:
                    # Unplugged, or taken by another program.
                    self._drop(name)
            if used:
                screen.show(now, dx, dy)
            elif screen.visible and now > screen.until:
                screen.hide()
            screen.display.flush()
            before = now
            taken = [c for c in self.controllers.values() if c.taken]
            if any(c.actions.moving for c in taken) or len(taken) < len(self.controllers) or not wanted:
                time.sleep(TICK)
            else:
                # Short enough to notice that it is not wanted anymore.
                select.select([c.fd for c in taken], [], [], 0.1)
