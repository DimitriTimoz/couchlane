"""What the server remembers about the player: time played, favorites, collections and preferences.

The session manager is the only one that writes the activity, and the control service the
only one that writes the preferences, so neither can overwrite the work of the other."""

import os
import re
import threading

from . import config

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}")
# What to do with an application when nobody is connected: minutes before it is closed
# (0 keeps it), and whether it is frozen in the meantime. Saves are backed up after a game.
# ``replay`` keeps the last minute of a game in memory, ready to be saved as a video.
DEFAULTS = {"idle_minutes": 0, "pause": False, "sounds": True, "backup": True, "replay": False}
IDLE_CHOICES = (0, 5, 15, 30, 60, 120, 240)
MAX_COLLECTIONS = 60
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


def _names(found):
    return [f for f in found if isinstance(f, str)] if isinstance(found, list) else []


def _change_list(key, app, wanted):
    with _lock:
        data = _preferences()
        found = [f for f in _names(data.get(key)) if f != app]
        data[key] = found + [app] if wanted else found
        config.write_json(_file("preferences.json"), data, 0o600)
    return data[key]


def favorites():
    return _names(_preferences().get("favorites"))


def set_favorite(app, wanted):
    return _change_list("favorites", app, wanted)


def hidden():
    return _names(_preferences().get("hidden"))


def set_hidden(app, wanted):
    return _change_list("hidden", app, wanted)


def collections():
    """{name: [ids]} of the lists made by the user."""
    data = _preferences().get("collections")
    return {name: _names(ids) for name, ids in data.items()} if isinstance(data, dict) else {}


def set_in_collection(name, app, wanted):
    """Add a game to a collection or remove it. An empty collection disappears."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > 40 or not name.isprintable():
        raise ValueError("The name of a collection has 1 to 40 characters")
    with _lock:
        data, found = _preferences(), collections()
        # The same name in other capitals is the same collection.
        name = next((known for known in found if known.casefold() == name.casefold()), name)
        if name not in found and len(found) >= MAX_COLLECTIONS:
            raise ValueError(f"There can be {MAX_COLLECTIONS} collections")
        ids = [i for i in found.get(name, []) if i != app]
        found[name] = ids + [app] if wanted else ids
        data["collections"] = {key: ids for key, ids in found.items() if ids}
        config.write_json(_file("preferences.json"), data, 0o600)
    return data["collections"]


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
