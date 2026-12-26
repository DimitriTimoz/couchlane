"""Moments: the exact state of a console game with its picture and the video before it, to play again.

RetroArch writes the state when it is asked to on its standard input, which nobody else can
reach. A moment is played with folders of its own for states and saves, so nothing that happens
in it can change the progress of the player.

A shared moment has a secret. Whoever has the link can watch it and play it, and nothing else."""

import errno
import glob
import os
import re
import secrets
import shutil
import threading
import time

from . import auth, config, library

PREFIX = "moment-"
ID = re.compile(r"[0-9a-f]{16}")
ANSWER_SECONDS = 5
MAX_LISTED = 500
MAX_MESSAGE = 200
# A disk without any room would harm the saves of every game.
KEEP_FREE = 1_000_000_000
FILES = {"picture": "picture.png", "clip": "clip.mp4", "try": "try.mp4"}
# RetroArch writes this one to the settings of the player when it closes, where it does nothing by itself.
LISTEN = {"stdin_cmd_enable": "true"}
ALONE = {
    "notification_show_save_state": "false",
    **{f"sort_{kind}_enable": "false" for kind in ("savestates", "savefiles")},
    **{f"sort_{kind}_by_content_enable": "false" for kind in ("savestates", "savefiles")},
    "savestates_in_content_dir": "false", "savefiles_in_content_dir": "false",
    "savestate_auto_load": "true", "savestate_auto_save": "false", "config_save_on_exit": "false",
}


class MomentError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def folder():
    return os.path.join(config.GAMES_DIR, "moments")


def _path(moment):
    if not isinstance(moment, str) or not ID.fullmatch(moment):
        raise MomentError("This moment does not exist", 404)
    return os.path.join(folder(), moment)


def _read(moment):
    info = config.read_json(os.path.join(_path(moment), "moment.json"))
    if not isinstance(info, dict) or not isinstance(info.get("app"), str):
        raise MomentError("This moment does not exist", 404)
    return info


def _public(moment, info):
    path = _path(moment)
    return {"id": moment, "app": info["app"], "name": info.get("name") or "", "when": info.get("when", 0),
            "clip": os.path.isfile(os.path.join(path, FILES["clip"])),
            "picture": os.path.isfile(os.path.join(path, FILES["picture"])),
            "message": info.get("message") or "",
            "installed": runner(info["app"]) is not None}


def _tried(moment):
    """When a friend last played it. The end of that is kept as a video."""
    try:
        return int(os.stat(os.path.join(_path(moment), FILES["try"])).st_mtime)
    except OSError:
        return None


def listing():
    found = []
    for path in glob.glob(os.path.join(glob.escape(folder()), "*", "moment.json")):
        moment = os.path.basename(os.path.dirname(path))
        try:
            info = _read(moment)
        except MomentError:
            continue
        found.append({**_public(moment, info), "shared": bool(info.get("secret")), "tried": _tried(moment)})
    found.sort(key=lambda m: (m["when"], m["id"]), reverse=True)
    return {"status": "ok", "moments": found[:MAX_LISTED]}


def delete(moment):
    _read(moment)
    shutil.rmtree(_path(moment))
    return {"status": "ok"}


def file(moment, kind):
    _read(moment)
    path = os.path.join(_path(moment), FILES.get(kind, "-"))
    if not os.path.isfile(path):
        raise MomentError("There is no such file", 404)
    return path


# --- Sharing -----------------------------------------------------------------

def share(moment, active, message=None):
    """Create the link, or make it useless. ``message`` is what the friend reads."""
    info = _read(moment)
    if message is not None:
        if not isinstance(message, str):
            raise MomentError("The message must be a text")
        info["message"] = " ".join(message.split())[:MAX_MESSAGE]
    if active and not info.get("secret"):
        info["secret"] = secrets.token_urlsafe(24)
    elif not active:
        info.pop("secret", None)
    config.write_json(os.path.join(_path(moment), "moment.json"), info, 0o600)
    return {"status": "ok", "key": f"{moment}.{info['secret']}" if active else None}


def opened(key):
    """The moment that a link opens, or None."""
    moment, _, secret = str(key).partition(".")
    try:
        known = _read(moment).get("secret")
    except MomentError:
        return None
    return moment if known and auth.equal(secret, known) else None


def shared(moment):
    return _public(moment, _read(moment))


# --- Games -------------------------------------------------------------------

def runner(app):
    """Command of a game that can be continued from its exact state, or None."""
    argv = library.command(app) if app.startswith("rom-") else None
    return argv if argv and os.path.basename(argv[0]) == "retroarch" else None


def _private():
    return os.path.join(config.RUN_DIR, "moment")


def source(app):
    """The game that is really played, for a moment too."""
    return _read(app[len(PREFIX):])["app"] if app.startswith(PREFIX) else app


def playing(app):
    """What the pages show of a moment that runs, or None."""
    if not app.startswith(PREFIX):
        return None
    try:
        info = _read(app[len(PREFIX):])
    except MomentError:
        return None
    return {"id": app[len(PREFIX):], "game": info["app"], "name": info.get("name") or "A moment"}


def available(app):
    try:
        return runner(source(app)) is not None
    except MomentError:
        return False


def _settings(name, values):
    path = os.path.join(config.RUN_DIR, name)
    config.write_atomic(path, "".join(f'{key} = "{value}"\n' for key, value in values.items()), 0o600)
    return path


def listening(argv, values):
    """The command of a game with these settings, which then takes requests on its standard input."""
    return [*argv[:-1], "--appendconfig", _settings("retroarch-live.cfg", {**LISTEN, **values}), argv[-1]]


def command(moment):
    """Command that continues a moment, away from the saves of the player."""
    info = _read(moment)
    argv = runner(info["app"])
    if not argv:
        raise MomentError("The game of this moment is not installed", 409)
    private, stem = _private(), os.path.splitext(os.path.basename(argv[-1]))[0]
    shutil.rmtree(private, ignore_errors=True)
    states, saves = os.path.join(private, "states"), os.path.join(private, "saves")
    for path in (states, saves):
        os.makedirs(path, 0o700)
    try:
        shutil.copyfile(os.path.join(_path(moment), "state"), os.path.join(states, f"{stem}.state.auto"))
        if os.path.isfile(os.path.join(_path(moment), "save")):
            shutil.copyfile(os.path.join(_path(moment), "save"), os.path.join(saves, f"{stem}.srm"))
    except OSError as e:
        raise MomentError(f"This moment cannot be read: {e.strerror}", 409) from None
    settings = _settings("retroarch-moment.cfg", {
        **LISTEN, **ALONE, "savestate_directory": states, "savefile_directory": saves})
    return [*argv[:-1], "--appendconfig", settings, argv[-1]]


# --- Taking one --------------------------------------------------------------

def _base(app, kind):
    return os.path.join(_private() if app.startswith(PREFIX) else os.path.join(config.GAMES_DIR, "retroarch"), kind)


def _found(app, kind, stem, suffix):
    return glob.glob(os.path.join(glob.escape(_base(app, kind)), "**", glob.escape(stem) + suffix), recursive=True)


def save_beside(app, state, stem):
    """The save that belongs to a state, or None. Another console can have a game with the same file name."""
    core = os.path.relpath(os.path.dirname(state), _base(app, "states"))
    for place in (core, "."):
        path = os.path.join(_base(app, "saves"), place, f"{stem}.srm")
        if os.path.isfile(path):
            return path
    return None


def _signature(paths):
    found = {}
    for path in paths:
        try:
            info = os.stat(path)
            found[path] = (info.st_ino, info.st_mtime_ns, info.st_size)
        except OSError:
            pass
    return found


class Snapshot:
    """The state of a running game, read in a thread: nothing in the session manager may wait."""

    _lock = threading.Lock()

    def __init__(self, app, pipe):
        self.app, self.when, self.state, self.save, self.error = app, time.time(), None, None, None
        self.thread = threading.Thread(target=self._run, args=(pipe,), daemon=True)
        self.thread.start()

    def _run(self, pipe):
        try:
            with self._lock:
                self._take(pipe)
        except (OSError, MomentError) as e:
            self.error = str(e)

    def _take(self, pipe):
        argv = runner(source(self.app))
        if not argv:
            raise MomentError("This game cannot be continued from a moment")
        stem = os.path.splitext(os.path.basename(argv[-1]))[0]

        def states():
            # The emulator writes the automatic one when it closes, perhaps right now. It is not touched.
            return [path for path in _found(self.app, "states", stem, ".state*") if not path.endswith((".state.auto", ".state.auto.png"))]
        # The emulator only writes to the slot of the player, which gets its content back.
        kept = {}
        for path in states():
            with open(path, "rb") as f:
                kept[path] = (f.read(), os.stat(path).st_mtime_ns)
        before = _signature(kept)
        pipe.write(b"SAVE_STATE\n")
        pipe.flush()
        end, last, written = time.monotonic() + ANSWER_SECONDS, None, None
        try:
            while time.monotonic() < end:
                time.sleep(0.1)
                now = {p: s for p, s in _signature(states()).items() if before.get(p) != s and s[2] and not p.endswith(".png")}
                if now and now == last:
                    written = next(iter(now))
                    with open(written, "rb") as f:
                        self.state = f.read()
                    break
                last = now
        finally:
            for path in _signature(states()):
                if path not in kept:
                    os.unlink(path)
            for path, (data, modified) in kept.items():
                if _signature([path]).get(path) != before[path]:
                    config.write_atomic(path, data)
                    os.utime(path, ns=(modified, modified))
        if not self.state:
            raise MomentError("The emulator did not answer. Its core may have no save states")
        save = save_beside(self.app, written, stem)
        if save:
            with open(save, "rb") as f:
                self.save = f.read()


def reserve():
    """A new folder. It becomes a moment once its description is written."""
    moment = secrets.token_hex(8)
    os.makedirs(folder(), exist_ok=True)
    if shutil.disk_usage(folder()).free < KEEP_FREE:
        raise OSError(errno.ENOSPC, "the games disk is almost full")
    os.makedirs(os.path.join(folder(), moment), 0o700)
    return moment


def store(moment, snapshot, picture):
    """Write what was taken. The video follows when it is ready."""
    path = _path(moment)
    try:
        snapshot.thread.join(ANSWER_SECONDS * 2 + 2)
        if not snapshot.state:
            raise MomentError(snapshot.error or "The emulator did not answer")
        app = source(snapshot.app)
        name = next((g["name"] for g in library.games() if g["id"] == app), "")
        config.write_atomic(os.path.join(path, "state"), snapshot.state, 0o600)
        if snapshot.save is not None:
            config.write_atomic(os.path.join(path, "save"), snapshot.save, 0o600)
        if picture:
            config.write_atomic(os.path.join(path, FILES["picture"]), picture, 0o600)
        config.write_json(os.path.join(path, "moment.json"), {"app": app, "name": name, "when": int(snapshot.when)}, 0o600)
    except BaseException:
        shutil.rmtree(path, ignore_errors=True)
        raise


def clean():
    """What was left by a server that stopped while it saved a moment."""
    for path in glob.glob(os.path.join(glob.escape(folder()), "*")):
        if ID.fullmatch(os.path.basename(path)) and not os.path.exists(os.path.join(path, "moment.json")):
            shutil.rmtree(path, ignore_errors=True)
