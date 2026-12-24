"""What the server remembers about the player: time played, favorites and preferences.

The session manager is the only one that writes the activity, and the control service the
only one that writes the preferences, so neither can overwrite the work of the other."""

import os
import re
import threading

from . import config

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}")
# What to do with an application when nobody is connected: minutes before it is closed
# (0 keeps it), and whether it is frozen in the meantime. Saves are backed up after a game.
DEFAULTS = {"idle_minutes": 0, "pause": False, "sounds": True, "backup": True}
IDLE_CHOICES = (0, 5, 15, 30, 60, 120, 240)
_lock = threading.Lock()


def _file(name):
    return os.path.join(config.HOME, ".config/kyber-gaming", name)


def _number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


# --- Activity ---------------------------------------------------------------

def activity():
    """{id: {"last": time, "seconds": total}} of everything that was started."""
    data = config.read_json(_file("activity.json"), {})
    return {key: {"last": _number(entry.get("last")), "seconds": _number(entry.get("seconds"))}
            for key, entry in (data.items() if isinstance(data, dict) else ())
            if NAME.fullmatch(key) and isinstance(entry, dict)}


def add_activity(app, now, seconds):
    data = activity()
    entry = data.setdefault(app, {"last": 0, "seconds": 0})
    entry["last"], entry["seconds"] = int(now), entry["seconds"] + max(0, int(seconds))
    config.write_json(_file("activity.json"), data, 0o600)


# --- Preferences --------------------------------------------------------------

def _preferences():
    data = config.read_json(_file("preferences.json"), {})
    return data if isinstance(data, dict) else {}


def favorites():
    found = _preferences().get("favorites")
    return [f for f in found if isinstance(f, str)] if isinstance(found, list) else []


def set_favorite(app, wanted):
    with _lock:
        data, found = _preferences(), [f for f in favorites() if f != app]
        data["favorites"] = found + [app] if wanted else found
        config.write_json(_file("preferences.json"), data, 0o600)
    return data["favorites"]


def settings():
    data = _preferences().get("settings")
    data = data if isinstance(data, dict) else {}
    minutes = data.get("idle_minutes")
    if minutes not in IDLE_CHOICES or isinstance(minutes, bool):
        try:
            minutes = max(0, int(os.environ.get("KYBER_IDLE_MINUTES", "0")))
        except ValueError:
            minutes = 0
    return {"idle_minutes": minutes,
            **{key: data[key] if isinstance(data.get(key), bool) else default
               for key, default in DEFAULTS.items() if isinstance(default, bool)}}


def change_settings(values):
    """Store the known settings of ``values``. Raises ValueError for a wrong value."""
    accepted = {}
    for key, value in values.items():
        if key == "idle_minutes" and value in IDLE_CHOICES and not isinstance(value, bool):
            accepted[key] = value
        elif isinstance(DEFAULTS.get(key), bool) and isinstance(value, bool):
            accepted[key] = value
        else:
            raise ValueError(f"'{str(key)[:40]}' is not a setting, or its value is wrong")
    with _lock:
        data = _preferences()
        stored = data.get("settings")
        data["settings"] = {**(stored if isinstance(stored, dict) else {}), **accepted}
        config.write_json(_file("preferences.json"), data, 0o600)
    return settings()
