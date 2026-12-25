"""Small X11 helper for the session manager."""

from Xlib import X, Xutil, display as xdisplay, error, protocol
from Xlib.protocol import request

HUB_CLASS = "kyberhub"
SHELL_CLASSES = {"tint2", "pcmanfm-desktop"}
PROPERTIES = ("WM_CLASS", "WM_NAME", "WM_TRANSIENT_FOR", "WM_NORMAL_HINTS", "_NET_WM_NAME", "_NET_WM_STATE", "_NET_WM_WINDOW_TYPE",
              "_NET_WM_USER_TIME", "_NET_WM_PID", "_MOTIF_WM_HINTS")


class Window:
    __slots__ = ("id", "handle", "wm_class", "title", "viewable", "iconic", "user_time", "kind",
                 "transient", "x", "y", "width", "height", "pid", "fixed", "bare", "fullscreen")

    def __init__(self, **values):
        for name in self.__slots__:
            setattr(self, name, values.get(name))

    @property
    def is_steam(self):
        # The windows of Windows games have a class like steam_app_70.
        return bool({"steam", "steamwebhelper"} & set(self.wm_class.split()))

    @property
    def is_placeholder(self):
        """Steam keeps an invisible helper window that must never be shown."""
        return self.is_steam and self.user_time == 0 and self.title.lower() != "steam"

    @property
    def shown(self):
        return bool(self.viewable and not self.iconic)


FILL, CENTER, KEEP = "fill", "center", "keep"


def arrange(window, others, screen):
    """Decide what to do with a new window, given the other windows of the application.

    The main window fills the screen. Everything next to it keeps the size it asked for:
    a tool window or a panel torn off the game is useless once it covers the game."""
    if window.kind != "NORMAL" or window.transient:
        return KEEP
    width, height = screen
    small = window.width < width * 0.9 or window.height < height * 0.9
    main = any(o.shown and not o.transient and o.kind == "NORMAL" and o.id != window.id
               and o.width * o.height > window.width * window.height for o in others)
    if small and window.bare and main:
        # Drawn and positioned by the application itself, like the panels of Dear ImGui.
        return KEEP
    if small and (window.fixed or main):
        return CENTER
    return FILL


def inside(window, screen):
    """Position that brings a window back on the screen, or None when it is reachable."""
    x = max(0, min(window.x, screen[0] - window.width))
    y = max(0, min(window.y, screen[1] - window.height))
    return (x, y) if (x, y) != (window.x, window.y) else None


class Desktop:
    def __init__(self, name=None):
        self.display = xdisplay.Display(name)
        # A window can disappear between two requests, which is not an error for us.
        self.display.set_error_handler(lambda *_: None)
        self.root = self.display.screen().root
        self._atoms = {}
        # New and closed windows are noticed at once instead of at the next check.
        self.root.change_attributes(event_mask=X.PropertyChangeMask)
        self.display.flush()

    def fileno(self):
        return self.display.fileno()

    def drain(self):
        """Forget the pending events and return whether there were any."""
        count = self.display.pending_events()
        for _ in range(count):
            self.display.next_event()
        return count > 0

    def atom(self, name):
        if name not in self._atoms:
            self._atoms[name] = self.display.intern_atom(name)
        return self._atoms[name]

    def _property(self, window, name):
        try:
            prop = window.get_full_property(self.atom(name), X.AnyPropertyType)
            return prop.value if prop else None
        except error.XError:
            return None

    def _ask(self, wid):
        """Send every question about a window, without waiting for an answer.

        On a busy GPU, the display server needs a long time for each one that is waited for."""
        connection = self.display.display
        questions = {name: request.GetProperty(display=connection, defer=True, delete=False, window=wid, property=self.atom(name),
                                               type=X.AnyPropertyType, long_offset=0, long_length=1024) for name in PROPERTIES}
        questions["attributes"] = request.GetWindowAttributes(display=connection, defer=True, window=wid)
        questions["geometry"] = request.GetGeometry(display=connection, defer=True, drawable=wid)
        # The frame of the window manager is the parent, so ask for the place on the screen.
        questions["place"] = request.TranslateCoords(display=connection, defer=True, src_wid=wid, dst_wid=self.root.id, src_x=0, src_y=0)
        return questions

    def _describe(self, wid, questions):
        failed, values = False, {}
        for name, question in questions.items():
            # Every answer is read, also when the window is gone.
            try:
                question.reply()
            except error.XError:
                failed = True
                continue
            if name in PROPERTIES:
                values[name] = question.value[1] if question.property_type else None
        if failed:
            return None
        attributes, geometry, place = (questions[name] for name in ("attributes", "geometry", "place"))

        def text(name, encoding):
            value = values[name]
            return value.decode(encoding, "replace").rstrip("\0") if isinstance(value, bytes) else ""

        def numbers(name):
            value = values[name]
            return [] if value is None or isinstance(value, bytes) else list(value)

        states, kinds = numbers("_NET_WM_STATE"), numbers("_NET_WM_WINDOW_TYPE")
        time, pid, motif = numbers("_NET_WM_USER_TIME"), numbers("_NET_WM_PID"), numbers("_MOTIF_WM_HINTS")
        # Flags, four numbers that are not used anymore, then the smallest and the largest size.
        hints = numbers("WM_NORMAL_HINTS")
        kind = next((k for k in ("DESKTOP", "DOCK", "DIALOG", "SPLASH", "NOTIFICATION", "UTILITY")
                     if self.atom("_NET_WM_WINDOW_TYPE_" + k) in kinds), "NORMAL")
        return Window(
            id=wid, handle=self.display.create_resource_object("window", wid),
            wm_class=text("WM_CLASS", "latin-1").replace("\0", " ").lower(),
            title=text("_NET_WM_NAME", "utf-8") or text("WM_NAME", "latin-1"), viewable=attributes.map_state == X.IsViewable,
            iconic=self.atom("_NET_WM_STATE_HIDDEN") in states,
            user_time=time[0] if time else None, kind=kind,
            transient=any(numbers("WM_TRANSIENT_FOR")), x=place.x, y=place.y, width=geometry.width, height=geometry.height,
            pid=pid[0] if pid else None,
            fixed=bool(len(hints) >= 9 and hints[0] & Xutil.PMinSize and hints[0] & Xutil.PMaxSize
                       and hints[5] == hints[7] > 0 and hints[6] == hints[8] > 0),
            bare=bool(len(motif) > 2 and motif[0] & 2 and motif[2] == 0),
            fullscreen=self.atom("_NET_WM_STATE_FULLSCREEN") in states)

    def list(self):
        """Managed windows, from the bottom to the top of the stack."""
        ids = self._property(self.root, "_NET_CLIENT_LIST_STACKING")
        if ids is None:
            ids = self._property(self.root, "_NET_CLIENT_LIST")
        asked = [(wid, self._ask(wid)) for wid in (ids if ids is not None else [])]
        found = [self._describe(wid, questions) for wid, questions in asked]
        return [w for w in found if w]

    def active_id(self):
        value = self._property(self.root, "_NET_ACTIVE_WINDOW")
        return value[0] if value is not None and len(value) else None

    def _message(self, window, name, *data):
        data = (list(data) + [0] * 5)[:5]
        event = protocol.event.ClientMessage(window=window, client_type=self.atom(name), data=(32, data))
        self.root.send_event(event, X.SubstructureRedirectMask | X.SubstructureNotifyMask)

    def activate(self, window):
        # Source 2 means "pager": window managers always obey, unlike with source 1.
        self._message(window.handle, "_NET_ACTIVE_WINDOW", 2, X.CurrentTime)
        self.display.flush()

    def set_state(self, window, enable, *names):
        for i in range(0, len(names), 2):
            pair = [self.atom("_NET_WM_STATE_" + n) for n in names[i:i + 2]]
            self._message(window.handle, "_NET_WM_STATE", int(enable), *(pair + [0])[:2], 2)
        self.display.flush()

    def minimize(self, window):
        self._message(window.handle, "WM_CHANGE_STATE", Xutil.IconicState)
        self.display.flush()

    def move(self, window, x, y):
        # Gravity north-west, x and y are given, and the request comes from a pager.
        self._message(window.handle, "_NET_MOVERESIZE_WINDOW", 1 | 1 << 8 | 1 << 9 | 2 << 12, x, y)
        self.display.flush()

    def attach(self, window, main):
        """Keep a window above another one, even when that one is in full screen."""
        window.handle.set_wm_transient_for(main.handle)
        self.display.flush()

    def picture(self, width):
        """The screen as (width, height, RGB rows), reduced to about ``width`` pixels."""
        full, height = self.size()
        step = max(1, full // width)
        rows = []
        for y in range(0, height - height % step, step):
            data = self.root.get_image(0, y, full, 1, X.ZPixmap, 0xFFFFFFFF).data
            row = bytearray(-(-full // step) * 3)
            row[0::3], row[1::3], row[2::3] = data[2::4 * step], data[1::4 * step], data[0::4 * step]
            rows.append(bytes(row))
        return -(-full // step), len(rows), rows

    def close(self, window):
        self._message(window.handle, "_NET_CLOSE_WINDOW", X.CurrentTime, 2)
        self.display.flush()

    def unmap(self, window):
        window.handle.unmap()
        self.display.flush()

    def restore_decorations(self, window):
        """Steam asks for no title bar, which leaves no visible way to close it."""
        hints = self._property(window.handle, "_MOTIF_WM_HINTS")
        if hints is not None and len(hints) > 2 and hints[0] & 2 and hints[2] == 0:
            window.handle.delete_property(self.atom("_MOTIF_WM_HINTS"))
            self.display.flush()

    def size(self):
        geometry = self.root.get_geometry()
        return geometry.width, geometry.height
