"""Invite a friend to play along from another place, with nothing but a link.

The link holds a login of its own, which the control API refuses. Kyber gives such a guest the
video, the sound and a controller, and no keyboard, mouse or clipboard (patches/*-guests.patch).
Both sides meet in two files: Kyber accepts guests while the first one names their invitation,
and lets their controllers through while the second one exists."""

import os
import secrets
import time

from . import config, processes

SECONDS = 12 * 3600
# A link that nobody has opened by then stops working.
OPEN_SECONDS = 30 * 60


def _invitation_file():
    return os.path.join(config.RUN_DIR, "invitation")


def _opened_file():
    return os.path.join(config.RUN_DIR, "invitation-opened")


def _play_file():
    return os.path.join(config.RUN_DIR, "guest-play")


def _remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _read(path):
    try:
        with open(path, encoding="ascii") as f:
            return f.read().strip()
    except (OSError, ValueError):
        return ""


def _current():
    """Name and end of the invitation, or None."""
    name = _read(_invitation_file())
    try:
        expires = int(name.partition("-")[0])
    except ValueError:
        return None
    now = time.time()
    lapsed = now >= expires - SECONDS + OPEN_SECONDS and _read(_opened_file()) != name
    return (name, expires) if expires > now and not lapsed else None


def opened():
    """A friend has followed the link: it keeps working until the invitation ends."""
    current = _current()
    if current and _read(_opened_file()) != current[0]:
        config.write_atomic(_opened_file(), f"{current[0]}\n", 0o600)


def sweep():
    """Remove an invitation that is over: Kyber accepts guests for as long as its file names one."""
    name = _read(_invitation_file())
    if not name or _current():
        return
    # A friend who is here has followed the link, even without having asked for the name of the game.
    if playing():
        config.write_atomic(_opened_file(), f"{name}\n", 0o600)
    if not _current():
        end()


def is_current(name):
    """Whether this invitation still counts."""
    current = _current()
    return bool(current) and bool(name) and name == current[0]


def players():
    """How many hosts and guests see the stream. Each one has an input service of its own, while
    a page that is only open has a connection to the same port."""
    found = [name for name in map(processes.name, processes.snapshot()) if "kynputserver" in name]
    visitors = sum("--guest" in name.split() for name in found)
    return len(found) - visitors, visitors


def playing():
    return players()[1]


def invited():
    """How many guests are there, or None without an invitation."""
    return playing() if _current() else None


def status(authenticator):
    current = _current()
    if not current:
        return {"active": False, "token": None, "expires": None, "playing": 0}
    return {"active": True, "token": authenticator.issue_guest(*current), "expires": current[1], "playing": playing()}


def invite():
    """Start an invitation, or keep the one that is there."""
    if not _current():
        expires = int(time.time()) + SECONDS
        config.write_atomic(_invitation_file(), f"{expires}-{secrets.token_hex(8)}\n", 0o600)


def end():
    """Kyber notices it within seconds, and disconnects the guests."""
    _remove(_invitation_file())


class Gate:
    """Lets the controllers of the guests through while a game is in front. Everything else on
    the screen, such as the hub, a launcher or a browser, belongs to the host."""

    def __init__(self):
        self.open = None

    def set(self, wanted):
        if wanted == self.open:
            return
        self.open = wanted
        try:
            config.write_atomic(_play_file(), "", 0o600) if wanted else _remove(_play_file())
        except OSError as e:
            print(f"[session] The controllers of the guests did not change: {e}")
