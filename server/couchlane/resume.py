"""Console games go on where they were left, like on the console itself.

RetroArch writes the state of the game when it closes, and loads it at the next start. A state
also contains the save of the cartridge, so it is only loaded while that save is still the one
that was there when the game closed. Otherwise a restored backup would be lost again."""

import glob
import hashlib
import os
import time

from . import config, moments

# A state that ends the game this soon is broken, for example after an update of the core.
BROKEN_SECONDS = 15
# Some disks only keep the time of a file roughly.
CLOCK_SECONDS = 2


def _states(stem):
    base = glob.escape(os.path.join(config.GAMES_DIR, "retroarch", "states"))
    return glob.glob(os.path.join(base, "**", glob.escape(stem) + ".state.auto"), recursive=True)


def _file():
    return os.path.join(config.GAMES_DIR, "retroarch", "resume.json")


def _known():
    known = config.read_json(_file())
    return known if isinstance(known, dict) else {}


def _save(app, state, stem):
    """What identifies the save that belongs to a state."""
    path = moments.save_beside(app, state, stem)
    if not path:
        return ""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _stem(app):
    argv = moments.runner(app)
    return os.path.splitext(os.path.basename(argv[-1]))[0] if argv else None


def possible(app):
    """Whether the game goes on where it was left."""
    known, stem = _known().get(app), _stem(app)
    if not stem or not isinstance(known, dict):
        return False
    # Another console can have a game with the same file name, in the folder of its own core.
    state = next((path for path in _states(stem) if os.path.relpath(path, config.GAMES_DIR) == known.get("state")), None)
    try:
        return bool(state) and _save(app, state, stem) == known.get("save")
    except OSError:
        return False


def games():
    """The games that go on where they were left."""
    return {app for app in _known() if possible(app)}


def settings(app, enabled, fresh):
    """What RetroArch has to do. ``fresh`` starts from the beginning."""
    word = {True: "true", False: "false"}
    return {"savestate_auto_save": word[enabled],
            "savestate_auto_load": word[enabled and not fresh and possible(app)]}


def closed(app, seconds, asked):
    """The game has ended after ``seconds``. ``asked`` when it was closed from outside."""
    stem = _stem(app)
    if not stem:
        return
    known = _known()
    if not asked and seconds < BROKEN_SECONDS and known.pop(app, None):
        print(f"[session] {app} does not go on from its last state. It starts from the beginning next time.")
    else:
        # After a crash there is only an older state. It must not replace the progress made since.
        since = time.time() - seconds - CLOCK_SECONDS
        written = [path for path in _states(stem) if os.stat(path).st_mtime >= since]
        if not written:
            return
        state = max(written, key=lambda path: os.stat(path).st_mtime)
        known[app] = {"state": os.path.relpath(state, config.GAMES_DIR), "save": _save(app, state, stem)}
    config.write_json(_file(), known, 0o600)
