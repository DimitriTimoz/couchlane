"""Console games go on where they were left, like on the console itself.

RetroArch writes the state of the game when it closes, and loads it at the next start. A state
also contains the save of the cartridge, so it is only loaded while that save is still the one
that was there when the game closed. Otherwise a restored backup would be lost again."""

import glob
import hashlib
import os

from . import config, moments

# A state that ends the game this soon is broken, for example after an update of the core.
BROKEN_SECONDS = 15


def _find(kind, stem, suffix):
    base = glob.escape(os.path.join(config.GAMES_DIR, "retroarch", kind))
    return sorted(glob.glob(os.path.join(base, "**", glob.escape(stem) + suffix), recursive=True))


def _file():
    return os.path.join(config.GAMES_DIR, "retroarch", "resume.json")


def _known():
    known = config.read_json(_file())
    return known if isinstance(known, dict) else {}


def _saves(stem):
    digest = hashlib.sha256()
    for path in _find("saves", stem, ".srm"):
        with open(path, "rb") as f:
            digest.update(f.read())
    return digest.hexdigest()


def _stem(app):
    argv = moments.runner(app)
    return os.path.splitext(os.path.basename(argv[-1]))[0] if argv else None


def possible(app):
    """Whether the game goes on where it was left."""
    known, stem = _known().get(app), _stem(app)
    try:
        return bool(known and stem and _find("states", stem, ".state.auto")) and _saves(stem) == known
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
    states = _find("states", stem, ".state.auto") if stem else []
    if not states:
        return
    known = _known()
    if not asked and seconds < BROKEN_SECONDS and known.pop(app, None):
        print(f"[session] {app} does not go on from its last state. It starts from the beginning next time.")
    else:
        known[app] = _saves(stem)
    config.write_json(_file(), known, 0o600)
