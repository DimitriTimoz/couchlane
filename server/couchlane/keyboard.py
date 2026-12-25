"""Type text and press shortcuts for clients without a real keyboard.

Phones, televisions and controllers have none, and browsers keep shortcuts such as
Alt+Tab for themselves."""

import threading
import time

from . import config

MAX_TEXT = 4000
KEY_PRESS, KEY_RELEASE = 2, 3
SHIFT = 0xFFE1
NAMES = {
    "ctrl": 0xFFE3, "alt": 0xFFE9, "shift": SHIFT, "super": 0xFFEB,
    "escape": 0xFF1B, "tab": 0xFF09, "enter": 0xFF0D, "backspace": 0xFF08, "delete": 0xFFFF,
    "insert": 0xFF63, "home": 0xFF50, "end": 0xFF57, "pageup": 0xFF55, "pagedown": 0xFF56,
    "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54, "space": 0x20, "print": 0xFF61,
    **{f"f{i}": 0xFFBD + i for i in range(1, 13)},
    **{c: ord(c) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
# These would lock the player out, or act on the host.
FORBIDDEN = ({"ctrl", "alt", "backspace"}, {"ctrl", "alt", "delete"},
             *({"ctrl", "alt", f"f{i}"} for i in range(1, 13)))
_lock = threading.Lock()


class KeyboardError(ValueError):
    pass


def keysym(character):
    code = ord(character)
    if character in "\n\t":
        return NAMES["enter" if character == "\n" else "tab"]
    # Latin-1 has its own numbers, everything else uses the Unicode range.
    return code if 0x20 <= code < 0x7F or 0xA0 <= code < 0x100 else 0x01000000 | code


def parse_shortcut(keys):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 4 or any(not isinstance(k, str) or k not in NAMES for k in keys):
        raise KeyboardError("Unknown key")
    if any(rule <= set(keys) for rule in FORBIDDEN):
        raise KeyboardError("This shortcut is not allowed")
    return [NAMES[k] for k in keys]


def parse_text(text):
    if not isinstance(text, str) or not text:
        raise KeyboardError("There is no text")
    if len(text) > MAX_TEXT:
        raise KeyboardError(f"The text is longer than {MAX_TEXT} characters")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return [keysym(c) for c in text if c in "\n\t" or c.isprintable()]


class Keyboard:
    def __init__(self, name=None):
        # Imported here so that the unit tests run without python-xlib.
        from Xlib import display
        from Xlib.ext import xtest
        self.display, self.fake_input = display.Display(name or config.DISPLAY), xtest.fake_input
        self.borrowed = {}
        self.free = None

    def send(self, kind, code):
        self.fake_input(self.display, kind, code)

    def borrow(self, symbol):
        """Give an unused key to a character that the layout does not have."""
        if symbol not in self.borrowed:
            if self.free is None:
                first, last = self.display.display.info.min_keycode, self.display.display.info.max_keycode
                table = self.display.get_keyboard_mapping(first, last - first + 1)
                self.free = [first + i for i, symbols in enumerate(table) if not any(symbols)][-12:]
            if not self.free:
                raise KeyboardError("The keyboard has no room for this character")
            code = self.free.pop(0)
            self.free.append(code)
            self.borrowed = {s: c for s, c in self.borrowed.items() if c != code}
            self.borrowed[symbol] = code
            self.display.change_keyboard_mapping(code, [[symbol, symbol]])
            self.display.sync()
            # Applications read the new layout before the key arrives.
            time.sleep(0.05)
        return self.borrowed[symbol]

    def find(self, symbol):
        """(key code, needs Shift)"""
        for code, level in sorted(self.display.keysym_to_keycodes(symbol), key=lambda k: k[1]):
            if level in (0, 1):
                return code, level == 1
        return self.borrow(symbol), False

    def type(self, symbols, pause=0.008):
        shift = self.display.keysym_to_keycode(SHIFT)
        for symbol in symbols:
            code, shifted = self.find(symbol)
            if shifted:
                self.send(KEY_PRESS, shift)
            self.send(KEY_PRESS, code)
            self.send(KEY_RELEASE, code)
            if shifted:
                self.send(KEY_RELEASE, shift)
            self.display.sync()
            time.sleep(pause)

    def press(self, symbols):
        codes = [self.find(s)[0] for s in symbols]
        for code in codes:
            self.send(KEY_PRESS, code)
            self.display.sync()
            time.sleep(0.02)
        # Games read the keyboard once per frame, and would miss a shorter press.
        time.sleep(0.06)
        for code in reversed(codes):
            self.send(KEY_RELEASE, code)
        self.display.sync()

    def close(self):
        for code in self.borrowed.values():
            self.display.change_keyboard_mapping(code, [[0, 0]])
        self.display.sync()
        self.display.close()


def _run(action):
    with _lock:
        keyboard = Keyboard()
        try:
            action(keyboard)
        finally:
            keyboard.close()


def type_text(text):
    symbols = parse_text(text)
    _run(lambda keyboard: keyboard.type(symbols))
    return {"status": "ok", "characters": len(symbols)}


def press(keys):
    symbols = parse_shortcut(keys)
    _run(lambda keyboard: keyboard.press(symbols))
    return {"status": "ok"}
