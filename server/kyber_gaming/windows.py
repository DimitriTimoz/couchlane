"""Small X11 helper for the session manager."""

from Xlib import X, Xutil, display as xdisplay, error, protocol

HUB_CLASS = "kyberhub"
SHELL_CLASSES = {"tint2", "pcmanfm-desktop"}


class Window:
    __slots__ = ("id", "handle", "wm_class", "title", "viewable", "iconic", "user_time", "kind",
                 "transient", "width", "height")

    def __init__(self, **values):
        for name in self.__slots__:
            setattr(self, name, values.get(name))

    @property
    def is_steam(self):
        return "steam" in self.wm_class

    @property
    def is_placeholder(self):
        """Steam keeps an invisible helper window that must never be shown."""
        return self.is_steam and self.user_time == 0 and self.title.lower() != "steam"


class Desktop:
    def __init__(self, name=None):
        self.display = xdisplay.Display(name)
        # A window can disappear between two requests, which is not an error for us.
        self.display.set_error_handler(lambda *_: None)
        self.root = self.display.screen().root
        self._atoms = {}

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

    def _describe(self, wid):
        window = self.display.create_resource_object("window", wid)
        try:
            attributes = window.get_attributes()
            geometry = window.get_geometry()
            wm_class = window.get_wm_class() or ("", "")
            title = self._property(window, "_NET_WM_NAME")
            title = title.decode("utf-8", "replace") if isinstance(title, bytes) else window.get_wm_name()
            transient = window.get_wm_transient_for()
        except (error.XError, AttributeError, UnicodeDecodeError):
            return None
        states = list(self._property(window, "_NET_WM_STATE") or [])
        kinds = list(self._property(window, "_NET_WM_WINDOW_TYPE") or [])
        time = self._property(window, "_NET_WM_USER_TIME")
        kind = next((k for k in ("DESKTOP", "DOCK", "DIALOG", "SPLASH", "NOTIFICATION", "UTILITY")
                     if self.atom("_NET_WM_WINDOW_TYPE_" + k) in kinds), "NORMAL")
        return Window(
            id=wid, handle=window, wm_class=" ".join(wm_class).lower(),
            title=str(title or ""), viewable=attributes.map_state == X.IsViewable,
            iconic=self.atom("_NET_WM_STATE_HIDDEN") in states,
            user_time=time[0] if time is not None and len(time) else None, kind=kind,
            transient=bool(transient), width=geometry.width, height=geometry.height)

    def list(self):
        """Managed windows, from the bottom to the top of the stack."""
        ids = self._property(self.root, "_NET_CLIENT_LIST_STACKING")
        if ids is None:
            ids = self._property(self.root, "_NET_CLIENT_LIST")
        found = [self._describe(wid) for wid in (ids if ids is not None else [])]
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
