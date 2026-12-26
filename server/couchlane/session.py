"""Session manager: shows the hub and runs one application at a time.

The hub stays open behind the application, minimized so that it costs nothing.
Going back to the hub leaves the application running, and resuming raises it again.
All state changes happen in ``tick``, which never blocks."""

import json
import os
import re
import selectors
import shutil
import signal
import socket
import subprocess
import threading
import time
import traceback
import uuid

from . import added, clients, config, gamepads, gpu, guests, launchers, launchers_setup, library, moments, pad_mouse, performance, pictures, processes, records, recorder, resume
from .windows import CENTER, FILL, HUB_CLASS, SHELL_CLASSES, Desktop, arrange, inside

HUB_URL = f"http://127.0.0.1:{config.CONTROL_PORT}/hub/"
HUB_PROFILE = "/tmp/kyber-hub-profile"
LOG_DIR = "/tmp/couchlane-logs"
GONE_SECONDS = 1
# How long the screen may stay empty before the hub comes back.
BLANK_SECONDS = 1.5
TITLE_BAR = 26
# A lost connection comes back within seconds, so a game is not frozen at once.
FREEZE_SECONDS = 45
SAVE_SECONDS = 60
# Less than this is no try.
TRY_SECONDS = 8
PAGE_SECONDS = 60
# A friend who left does not keep the server, and neither does one who never leaves.
FRIEND_LEFT_SECONDS, FRIEND_SECONDS = 30, 3600
TICK = 0.25
IDLE_TICK = 1.0


LOGIN = re.compile(r"sign in to steam|se connecter|steam login", re.I)


class Profile:
    """How one kind of application behaves."""

    # Seconds without any window before a still running application counts as closed.
    windowless = 6
    fullscreen = False
    stop_seconds = 6
    game = re.compile(r"$^")
    # Applications of one family share a process, which is kept when one replaces another.
    family = None
    # A launcher itself must go on while its game is frozen, or its downloads stop.
    launcher = False
    # Seconds until an application that shows nothing is given up. None waits forever.
    start_seconds = None

    def command(self, argv):
        return argv

    def prepare(self, manager):
        pass

    def stop_command(self):
        return None

    def reopen(self, argv):
        """Command that shows the window of an application that runs without one."""
        return None

    def adjust(self, manager, windows):
        pass

    def needs_mouse(self, window):
        """Whether the active window, or None, cannot be used with a controller."""
        return False

    def shared(self, window):
        """Whether guests may play in the active window, or None."""
        return True

    def patience(self, app, names):
        """Seconds without a window, given the names of the running processes."""
        return self.windowless

    def accept(self, window):
        return not window.is_placeholder and window.kind in ("NORMAL", "DIALOG", "SPLASH")


class Steam(Profile):
    family = "steam"
    launcher = True
    windowless = 10
    stop_seconds = 15
    # Steam itself runs in pressure-vessel too, so that name says nothing about games.
    game = re.compile(r"SteamLaunch AppId=|/reaper ")

    def command(self, argv):
        options = os.environ.get("STEAM_CEF_OPTS", "-no-cef-sandbox").split()
        if os.environ.get("STEAM_GPU_WEBVIEWS", "auto").strip().lower() != "on":
            # Big Picture is black without it, with NVIDIA and with software rendering.
            options.append("-cef-disable-gpu-compositing")
        return ["/usr/local/bin/couchlane", "run-steam", *argv, *(o for o in options if o not in argv)]

    def prepare(self, manager):
        launchers_setup.clean_steam_locks()
        launchers_setup.configure_steam(manager.owner)

    def stop_command(self):
        return ["/usr/games/steam", "-shutdown"]

    def reopen(self, argv):
        return ["/usr/games/steam", "steam://open/main"]

    def accept(self, window):
        popup = window.is_steam and re.search(r"special offers|notification|news", window.title, re.I)
        return super().accept(window) and not popup

    def needs_mouse(self, window):
        # Its questions and its desktop client. Big Picture fills the screen.
        return bool(window and window.is_steam and not window.fullscreen)

    def shared(self, window):
        return bool(window and not window.is_steam)

    def patience(self, app, names):
        # Steam also has no window while it installs an update, restarts or signs in.
        # Its web views only run once it is ready.
        ready = app.settled and any("steamwebhelper" in name for name in names)
        return self.windowless if ready else 180

    def settle(self, manager, windows):
        """Return whether the login window is shown, and note when Steam itself is."""
        login = [w for w in windows if w.is_steam and LOGIN.search(w.title)]
        if any("steamwebhelper" in w.wm_class and w.viewable and w not in login and self.accept(w) for w in windows):
            manager.app.settled = True
        return bool(login)

    def adjust(self, manager, windows):
        steam = [w for w in windows if w.is_steam]
        login = self.settle(manager, windows)
        for window in steam:
            if window.is_placeholder:
                if login and window.viewable:
                    manager.desktop.unmap(window)
            else:
                manager.desktop.restore_decorations(window)


class BigPicture(Steam):
    fullscreen = True

    def reopen(self, argv):
        return ["/usr/games/steam", "steam://open/bigpicture"]

    def adjust(self, manager, windows):
        self.settle(manager, windows)
        if any(self.accept(w) and w.viewable for w in windows):
            for window in windows:
                if window.is_placeholder and window.viewable:
                    manager.desktop.unmap(window)


class SteamGame(Steam):
    """One game, started by Steam in the background."""
    windowless = 6
    start_seconds = 300
    client = re.compile(r"steam|steam big picture mode|friends list|special offers|.* - steam", re.I)

    def command(self, argv):
        return super().command(argv)

    def reopen(self, argv):
        return None

    launching = None

    def accept(self, window):
        # Its questions and errors still have to be answered, only the client stays hidden.
        if not super().accept(window) or window.is_steam and self.client.fullmatch(window.title.strip()):
            return False
        if window.is_steam and window.title.startswith("Launching"):
            # Usually gone at once. When it stays, it prepares shaders and offers to skip that.
            self.launching = self.launching or time.monotonic()
            return time.monotonic() - self.launching > 8
        return True

    def patience(self, app, names):
        return self.windowless


class Heroic(Profile):
    family = "heroic"
    launcher = True
    windowless = 8
    stop_seconds = 8
    game = re.compile(r"wineserver|/proton |legendary|gogdl|nile|umu-run", re.I)

    def shared(self, window):
        return bool(window and "heroic" not in window.wm_class.split())

    def command(self, argv):
        return argv if "--no-sandbox" in argv else argv + ["--no-sandbox"]

    def reopen(self, argv):
        return self.command(argv)

    def prepare(self, manager):
        launchers_setup.configure_heroic(manager.owner, manager.desktop.size())


class HeroicGame(Heroic):
    windowless = 15
    start_seconds = 300

    def reopen(self, argv):
        return None

    def accept(self, window):
        return super().accept(window) and "heroic" not in window.wm_class.split()


class Browser(Profile):
    def shared(self, window):
        return False

    def needs_mouse(self, window):
        return not (window and window.fullscreen)

    def command(self, argv):
        flags = [f for f in manager_chrome_flags() if f != "--disable-gpu"]
        width, height = Manager.current.desktop.size()
        return argv + [
            "--no-first-run", "--no-default-browser-check", "--start-maximized",
            "--window-position=0,0", f"--window-size={width},{height}", *sandbox_flags(), *flags]

    def prepare(self, manager):
        # Use the title bar of the window manager, which has a close button.
        path = os.path.join(config.HOME, ".config/google-chrome/Default/Preferences")
        if not os.path.exists(path):
            config.write_json(path, {"browser": {"custom_chrome_frame": False}}, 0o600, manager.owner)
        # What it downloads can then be installed from the library.
        settings = config.read_json(path)
        if isinstance(settings, dict) and isinstance(settings.setdefault("download", {}), dict) \
                and not settings["download"].get("default_directory"):
            os.makedirs(added.downloads(), exist_ok=True)
            settings["download"]["default_directory"] = added.downloads()
            config.write_json(path, settings, 0o600, manager.owner)


class RetroArch(Profile):
    fullscreen = True

    def command(self, argv):
        return argv if "--fullscreen" in argv else argv + ["--fullscreen"]


class Rom(Profile):
    """One console game. Its command already asks the emulator for the full screen."""
    fullscreen = True


class Moment(Rom):
    """A console game that continues from a moment."""


class DesktopMode(Profile):
    windowless = None

    def shared(self, window):
        return False

    def needs_mouse(self, window):
        return not (window and window.fullscreen)


class AddedGame(Profile):
    """A game that comes from no store, or its installer."""
    windowless = 20
    start_seconds = 600
    game = re.compile(r"wineserver|umu-run", re.I)
    setup = False

    def __init__(self, app=""):
        self.app = app

    def prepare(self, manager):
        self.setup = added.is_setup(self.app)

    def shared(self, window):
        return not self.setup

    def needs_mouse(self, window):
        return self.setup


PROFILES = {
    "steam": Steam, "steam-bigpicture": BigPicture, "heroic": Heroic, "browser": Browser,
    "retroarch": RetroArch, "desktop": DesktopMode,
}


def profile_of(app):
    if app.startswith("steam-") and app not in PROFILES:
        return SteamGame()
    if re.match(r"(epic|gog|amazon|sideload)-", app):
        return HeroicGame()
    if app.startswith(added.PREFIX):
        return AddedGame(app)
    if app.startswith("rom-"):
        return Rom()
    if app.startswith(moments.PREFIX):
        return Moment()
    return PROFILES.get(app, Profile)()


def downloading():
    """Whether Steam is installing or updating something."""
    return any(game["progress"] is not None for game in library.games())


def sandbox_flags():
    """Chrome's sandbox needs user namespaces, which some hosts forbid."""
    try:
        works = subprocess.run(["unshare", "--user", "--pid", "--fork", "true"],
                               capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        works = False
    return [] if works else ["--no-sandbox", "--test-type"]


def manager_chrome_flags():
    return gpu.chrome_flags(gpu.load_report(), gpu.active_display())


class Session:
    def __init__(self, app, profile):
        self.app, self.profile = app, profile
        self.id = uuid.uuid4().hex
        self.started = time.monotonic()
        self.window_seen = False
        self.windowless_since = None
        self.gone_since = None
        self.settled = False
        self.stopping = None
        self.killed = False
        self.focus = None
        self.windows = []
        # The hub took over because no window was left on the screen.
        self.parked = False
        self.blank_since = None
        self.frozen = set()
        # The launcher that was open before one of its games, shown again afterwards.
        self.origin = None
        # The player's choice to use the controller as a mouse. None leaves it to the profile.
        self.mouse = None
        # A game that has only shown the questions of Steam so far is still starting.
        self.own_window = False
        self.answered = False
        self.unsaved = 0.0
        self.counted = time.monotonic()
        # The standard input of an emulator that takes requests.
        self.pipe = None
        # What the game was like when the menu opened.
        self.snapshot = None
        # Started by somebody who has only the link of a moment.
        self.friend = False
        self.visited = time.monotonic()
        # The moment that is played, for the pages.
        self.moment = moments.playing(app)


class Manager:
    current = None
    # The frame limit and the measurements in use.
    tuned = None

    def __init__(self):
        Manager.current = self
        self.desktop = Desktop(config.DISPLAY)
        self.owner = (os.getuid(), os.getgid())
        self.app = None
        self.view = "hub"
        # The hub opens its quick menu over a picture of the application.
        self.menu = False
        self.next = None
        self.error = None
        self.hub_id = None
        self.hub_started = 0.0
        self.hub_failures = 0
        self.placed = set()
        self.home = gamepads.HomeCombo()
        self.pad_mouse = pad_mouse.PadMouse()
        self.recorder = recorder.Recorder()
        self.guests = guests.Gate()
        self.quit = False
        self.preview = None
        self.present = True
        self.failed = None
        self.seen_twice = 0
        self.alone_since = None
        self.checked = 0.0
        self.page_since = None
        self.screen = None
        self.moment = {"saving": False, "last": None, "error": None}
        moments.clean()
        os.makedirs(LOG_DIR, exist_ok=True)

    # --- Processes ----------------------------------------------------

    def environment(self, session_id, app):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AUTH_PASSWORD", "LD_LIBRARY_PATH")}
        env.update(gpu.session_env(gpu.load_report(), gpu.active_display()))
        env.update({
            processes.MARKER: session_id, "HOME": config.HOME, "USER": config.GAMER,
            "PATH": launchers.SEARCH_PATH, "XCURSOR_SIZE": "24", "XDG_CURRENT_DESKTOP": "openbox"})
        if app != "hub":
            env.update(performance.environment(app))
        return env

    def spawn(self, argv, session_id, log, listens=False):
        path = os.path.join(LOG_DIR, f"{log}.log")
        with open(path, "ab") as out:
            if out.tell() > 5_000_000:
                out.truncate(0)
            out.write(f"\n--- {time.strftime('%F %T')} {argv[0]}\n".encode())
            out.flush()
            child = subprocess.Popen(argv, stdin=subprocess.PIPE if listens else subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                     env=self.environment(session_id, log), cwd=config.HOME, start_new_session=True)
        processes.track(session_id, child.pid)
        return child.stdin

    # --- Hub ------------------------------------------------------------

    def start_hub(self):
        now = time.monotonic()
        if now - self.hub_started < min(30, 2 ** self.hub_failures):
            return
        self.hub_failures = 0 if now - self.hub_started > 60 else self.hub_failures + 1
        self.hub_started = now
        self.hub_id = "hub-" + uuid.uuid4().hex
        shutil.rmtree(HUB_PROFILE, ignore_errors=True)
        os.makedirs(os.path.join(HUB_PROFILE, "Default"), mode=0o700)
        config.write_json(os.path.join(HUB_PROFILE, "Default/Preferences"), {"translate": {"enabled": False}}, 0o600)
        creds = config.read_json(config.CREDENTIALS_FILE, {}) or {}
        width, height = self.desktop.size()
        print("[session] Starting the hub.")
        self.spawn([
            "/opt/google/chrome/chrome", "--class=KyberHub", "--kiosk",
            f"--window-size={width},{height}", "--window-position=0,0",
            "--no-first-run", "--no-default-browser-check", "--noerrdialogs", "--disable-infobars",
            "--disable-session-crashed-bubble", "--disable-component-update", "--disable-sync",
            "--disable-background-networking", "--disable-features=Translate,OptimizationHints,MediaRouter",
            "--disable-pinch", "--overscroll-history-navigation=0", "--password-store=basic",
            "--autoplay-policy=no-user-gesture-required",
            f"--user-data-dir={HUB_PROFILE}", *sandbox_flags(),
            *manager_chrome_flags(),
            # The fragment is never sent over the network, and the page removes it at once.
            f"--app={HUB_URL}#kiosk={creds.get('kiosk_token', '')}",
        ], self.hub_id, "hub")

    # --- Commands ---------------------------------------------------------

    def handle(self, request):
        action = request.get("action")
        if action == "status":
            return self.status()
        if action == "launch":
            return self.request_launch(request.get("app"), bool(request.get("restart")))
        if action == "play-moment":
            return self.play_moment(request.get("id"), bool(request.get("friend")))
        if action == "save-moment":
            return self.save_moment()
        if action == "hub":
            self.menu = False
            self.show_hub()
        elif action == "menu":
            if not self.app or not self.app.window_seen:
                return {"status": "error", "error": "Nothing is running"}
            self.open_menu()
        elif action == "resume":
            if not self.app or self.app.stopping:
                return {"status": "error", "error": "Nothing is running"}
            if not self.show_app(request.get("window")):
                return {"status": "error", "error": "It is running without a window"}
        elif action == "mouse":
            if not self.app or self.app.stopping:
                return {"status": "error", "error": "Nothing is running"}
            self.app.mouse = bool(request.get("enabled"))
            self.show_app()
        elif action == "record":
            if not self.app or self.app.stopping or not self.app.window_seen:
                return {"status": "error", "error": "Nothing is running"}
            if request.get("enabled"):
                self.recorder.start(self.app.app)
                self.show_app()
            else:
                self.recorder.finish()
        elif action == "save-replay":
            if not self.recorder.save_replay():
                return {"status": "error", "error": "Nothing has been kept yet"}
        elif action == "next-window":
            self.next_window()
        elif action == "stop":
            self.next = None
            self.stop_app()
            self.show_hub()
        elif action == "close-window":
            self.close_window()
        else:
            return {"status": "error", "error": "Unknown action"}
        return {"status": "ok", **self.status()}

    def status(self):
        app = self.app
        state = "idle" if not app else "stopping" if app.stopping else "running" if app.window_seen else "starting"
        return {
            "status": "ok", "state": state, "view": self.view, "app": app.app if app else None,
            "windows": [{"id": w.id, "title": w.title or w.wm_class.split(" ")[0], "minimized": bool(w.iconic),
                         "active": w.id == app.focus} for w in app.windows] if app else [],
            "menu": self.menu, "paused": bool(app and app.frozen), "connected": self.present,
            "mouse": self.uses_mouse(), "background": bool(app and app.parked), "preview": self.preview if app else None,
            "next": self.next, "seconds": round(time.monotonic() - app.started) if app else 0,
            "video": self.recorder.status(), "error": self.error,
            "performance": performance.status(app.app) if app else None, "guests": guests.invited(),
            "resumes": bool(app and app.pipe and not app.moment and records.settings()["resume"]),
            "moment": {**self.moment, "available": bool(app and app.pipe and not app.friend),
                       "playing": {**app.moment, "friend": app.friend} if app and app.moment else None}}

    def play_moment(self, moment, friend):
        # Before anything else: the command prepares the folder that a running moment uses.
        if friend and (self.app or self.next or guests.players()[0]):
            return {"status": "error", "error": "Somebody is using the server. Try again later"}
        try:
            moments.command(moment)
        except moments.MomentError as e:
            return {"status": "error", "error": str(e)}
        name = moments.PREFIX + moment
        result = self.request_launch(name, restart=True)
        if friend and self.app and self.app.app == name:
            self.app.friend = True
        return result

    def save_moment(self):
        app = self.app
        if not app or app.stopping or not app.window_seen or not app.pipe or app.friend:
            return {"status": "error", "error": "This game cannot be continued from a moment"}
        if self.moment["saving"]:
            return {"status": "error", "error": "A moment is already being saved"}
        snapshot = app.snapshot if self.menu else None
        snapshot = snapshot or moments.Snapshot(app.app, app.pipe)
        app.snapshot = None
        self.moment = {"saving": True, "last": None, "error": None}
        picture = None
        try:
            if self.view == "app":
                picture = pictures.png(*self.desktop.picture(960), level=1)
            elif self.preview:
                with open(config.PREVIEW_FILE, "rb") as f:
                    picture = f.read()
        except Exception as e:
            print(f"[session] The moment has no picture: {type(e).__name__}: {e}")
        try:
            moment = moments.reserve()
        except OSError as e:
            self.moment = {"saving": False, "last": None, "error": f"The moment was not saved: {e.strerror}"}
            return {"status": "error", "error": self.moment["error"]}
        ready = threading.Event()
        self.recorder.save_clip(os.path.join(moments.folder(), moment, moments.FILES["clip"]), ready)

        def finish():
            error = None
            try:
                moments.store(moment, snapshot, picture)
                # The video ends a moment later than the state, which is enough to play it.
                ready.wait(120)
            except Exception as e:
                print(f"[session] The moment was not saved: {type(e).__name__}: {e}")
                error = f"The moment was not saved: {e}"
            self.moment = {"saving": False, "last": None if error else moment, "error": error}
        threading.Thread(target=finish, daemon=True, name="moment").start()
        return {"status": "ok", **self.status()}

    def request_launch(self, app, restart=False):
        argv = self.command_of(app)
        if argv is None:
            return {"status": "error", "error": f"'{app}' is unknown or not installed"}
        self.error = None
        if self.app and not self.app.stopping:
            if self.app.app == app and not restart:
                self.next = None
                self.show_app()
                return {"status": "ok", **self.status()}
            if self.hand_over(app):
                return {"status": "ok", **self.status()}
            self.next, self.next_fresh = app, restart
            self.show_hub()
            self.stop_app()
        elif self.app:
            self.next, self.next_fresh = app, restart
        else:
            self.launch(app, restart)
        return {"status": "ok", **self.status()}

    @staticmethod
    def command_of(app):
        if app == "desktop":
            return []
        if isinstance(app, str) and app.startswith(moments.PREFIX):
            try:
                return moments.command(app[len(moments.PREFIX):])
            except moments.MomentError:
                return None
        return launchers.command(app)

    def launch(self, app, fresh=False):
        profile = profile_of(app)
        self.app = Session(app, profile)
        self.placed.clear()
        print(f"[session] Starting {app}.")
        try:
            profile.prepare(self)
        except Exception as e:
            print(f"[session] Preparing {app} failed: {type(e).__name__}: {e}")
        self.tune(app)
        try:
            if app == "desktop":
                self.spawn(["tint2"], self.app.id, "desktop")
                self.spawn(["pcmanfm", "--desktop"], self.app.id, "desktop")
                self.app.window_seen = True
                self.show_app()
            else:
                argv = self.command_of(app)
                if argv is None:
                    raise OSError("it is not installed anymore")
                if app.startswith("rom-") and moments.available(app):
                    argv = moments.listening(argv, resume.settings(app, records.settings()["resume"], fresh))
                listens = "--appendconfig" in argv
                self.app.pipe = self.spawn(profile.command(argv), self.app.id, app, listens)
        except OSError as e:
            self.finish(f"{app} could not be started: {e}")

    def hand_over(self, name):
        """Start a game with the launcher that is already open, instead of restarting it."""
        app, profile = self.app, profile_of(name)
        if not profile.family or profile.family != app.profile.family or not isinstance(profile, (SteamGame, HeroicGame)):
            return False
        names = [processes.name(pid) for pid in processes.members(app.id)]
        if not app.window_seen or any(app.profile.game.search(n) for n in names):
            return False
        argv = launchers.command(name)
        if not argv:
            return False
        print(f"[session] Starting {name} with {app.app}.")
        self.save_activity(app)
        origin = app.origin or (app.app if app.windows else None)
        app.app, app.profile, app.origin = name, profile, origin
        app.started = app.counted = time.monotonic()
        app.window_seen, app.windows, app.focus, app.windowless_since, app.mouse = False, [], None, None, None
        app.own_window = app.answered = False
        self.show_hub()
        self.tune(name)
        self.spawn(profile.command(argv), app.id, name)
        return True

    def hand_back(self):
        """The game has ended and its launcher is still there."""
        app = self.app
        print(f"[session] {app.app} has ended, going back to {app.origin}.")
        self.save_activity(app)
        app.app, app.origin = app.origin, None
        app.profile = profile_of(app.app)
        app.settled, app.windowless_since, app.focus, app.mouse = True, None, None, None
        self.show_hub()

    def stop_app(self):
        app = self.app
        if not app or app.stopping:
            return
        self.wake()
        self.keep_try(app)
        print(f"[session] Stopping {app.app}.")
        app.stopping = time.monotonic()
        command = app.profile.stop_command()
        if command and processes.members(app.id):
            try:
                self.spawn(command, app.id, app.app)
                return
            except OSError:
                pass
        processes.terminate(processes.members(app.id))

    def finish(self, error=None):
        if error:
            print(f"[session] {error}")
        self.error = error
        if self.app:
            self.save_activity(self.app)
            if self.app.pipe and not self.app.moment:
                self.remember_state(self.app)
            if self.app.friend:
                self.keep_try(self.app)
                # The link was for this moment, not for what is played next.
                guests.end()
            if self.app.pipe:
                try:
                    self.app.pipe.close()
                except OSError:
                    pass
        self.app = self.preview = None
        self.menu = False
        upcoming, self.next = self.next, None
        if upcoming:
            self.launch(upcoming, self.next_fresh)
        else:
            self.show_hub()

    # --- Windows ----------------------------------------------------------

    @staticmethod
    def is_hub(window):
        return HUB_CLASS in window.wm_class

    def app_windows(self, windows):
        return [w for w in windows if not self.is_hub(w) and w.kind not in ("DESKTOP", "DOCK")
                and not SHELL_CLASSES & set(w.wm_class.split())]

    def show_hub(self, parked=False):
        self.recorder.cut()
        windows = self.desktop.list()
        if self.app:
            if self.view == "app":
                active = self.desktop.active_id()
                if any(w.id == active for w in self.app.windows):
                    self.app.focus = active
                if any(w.shown for w in self.app.windows):
                    self.take_preview()
            self.app.parked = parked
            self.app.blank_since = None
        self.view = "hub"
        for window in windows:
            if self.is_hub(window):
                self.desktop.activate(window)
                self.desktop.set_state(window, True, "FULLSCREEN")

    def open_menu(self):
        app = self.app
        if app.pipe and self.view == "app" and not app.friend:
            # The game goes on behind the menu. A moment is what the player saw before it.
            app.snapshot = moments.Snapshot(app.app, app.pipe)
        self.show_hub()
        self.menu = True

    def take_preview(self):
        """Picture of the application for the hub."""
        try:
            config.write_atomic(config.PREVIEW_FILE, pictures.png(*self.desktop.picture(960), level=1), 0o600)
            self.preview = time.time_ns() // 1_000_000
        except Exception as e:
            print(f"[session] No preview: {type(e).__name__}: {e}")

    def show_app(self, wanted=None):
        """Bring the application back. Return whether it has something to show."""
        app = self.app
        windows = self.desktop.list()
        candidates = [w for w in self.app_windows(windows) if app.profile.accept(w)]
        if not app.window_seen:
            return True
        if not candidates and app.app != "desktop":
            command = app.profile.reopen(launchers.command(app.app) or [])
            if command:
                # The hub stays until the window is there.
                app.parked = True
                self.spawn(command, app.id, app.app)
            return bool(command)
        self.view, self.menu = "app", False
        app.parked = False
        app.blank_since = None
        if candidates:
            # A dialog can wait behind the window that was used last.
            chosen = next((w for w in candidates if w.id == wanted), None) \
                or next((w for w in candidates if w.id == app.focus), None) \
                or next((w for w in reversed(candidates) if w.shown), candidates[-1])
            app.focus = chosen.id
            self.desktop.activate(chosen)
        for window in windows:
            if self.is_hub(window):
                self.desktop.minimize(window)
        return True

    def next_window(self):
        app = self.app
        if not app or not app.windows:
            return
        order = sorted(w.id for w in app.windows)
        current = self.desktop.active_id() if self.view == "app" else app.focus
        self.show_app(order[(order.index(current) + 1) % len(order)] if current in order else order[0])

    def close_window(self):
        active = self.desktop.active_id()
        for window in self.app_windows(self.desktop.list()):
            if window.id == active:
                self.desktop.close(window)

    def place(self, window, windows):
        """Arrange a new window once. The player is free to move it afterwards."""
        if window.id in self.placed:
            return
        self.placed.add(window.id)
        screen = self.desktop.size()
        choice = arrange(window, windows, screen)
        if choice == FILL:
            states = ("FULLSCREEN",) if self.app.profile.fullscreen else ("MAXIMIZED_VERT", "MAXIMIZED_HORZ")
            self.desktop.set_state(window, True, *states)
            return
        covering = next((w for w in windows if w.fullscreen and w.shown and w.id != window.id
                         and w.pid == window.pid is not None), None)
        if covering and not window.transient:
            self.desktop.attach(window, covering)
        if choice == CENTER:
            self.desktop.set_state(window, False, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")
            self.desktop.move(window, max(0, (screen[0] - window.width) // 2),
                              max(TITLE_BAR, (screen[1] - window.height) // 2))
            self.desktop.activate(window)
        else:
            self.recover(window, screen)

    def recover(self, window, screen):
        """A window outside of the screen cannot be reached, for example after a change of size."""
        position = inside(window, screen)
        if position and window.shown and not window.fullscreen and window.width < screen[0]:
            self.desktop.move(window, *position)

    def uses_mouse(self):
        """Whether the controller is a mouse in the application."""
        app = self.app
        if not app or app.stopping or not app.window_seen:
            return False
        if app.mouse is not None:
            return app.mouse
        return app.profile.needs_mouse(self.active_window())

    def active_window(self):
        active = self.desktop.active_id() if self.view == "app" else self.app.focus
        return next((w for w in self.app.windows if w.id == active), None)

    def welcomes_guests(self):
        app = self.app
        return bool(app and not app.stopping and app.window_seen and self.view == "app" and app.blank_since is None
                    and not self.uses_mouse() and app.profile.shared(self.active_window()))

    # --- Main loop ----------------------------------------------------------

    def tick(self):
        try:
            self.update()
        finally:
            self.pad_mouse.enable(self.view == "app" and self.uses_mouse())
            self.guests.set(self.welcomes_guests())
            guests.sweep()
            self.record()
            if self.app:
                self.tune(self.app.app)

    def tune(self, app):
        """Give the running game its frame limit, when that has changed."""
        wanted = performance.status(app)
        if wanted is None or wanted == self.tuned:
            return
        self.tuned = wanted
        try:
            performance.apply(wanted)
        except OSError as e:
            print(f"[session] The frame limit was not changed: {e}")

    def record(self):
        app = self.app if self.app and self.app.app != "desktop" and not self.app.stopping else None
        if self.recorder.recording and not self.present:
            self.recorder.finish()
        playing = bool(app and app.window_seen and self.view == "app" and app.blank_since is None and self.present)
        friend = bool(app and app.friend)
        if friend:
            # Nobody sees what happens after they left.
            playing = playing and not app.stopping and app.visited == self.checked
        self.recorder.update(app.app if app else None, playing, friend or records.settings()["replay"], self.desktop.size())

    def update(self):
        processes.reap()
        windows = self.desktop.list()
        hub = [w for w in windows if self.is_hub(w)]
        if not hub and not (self.hub_id and time.monotonic() - self.hub_started < 15
                            and processes.members(self.hub_id)):
            if self.hub_id:
                processes.kill(processes.members(self.hub_id))
            self.start_hub()
        if self.home.triggered():
            if self.view == "app":
                self.open_menu()
                return
            if self.app and self.app.window_seen and not self.app.parked:
                self.show_app()
                return
        self.watch_clients()
        if self.app:
            self.watch_app(windows)
        # A hub that has just started must not cover a running application.
        if self.view == "app" and self.app and any(not w.iconic for w in hub):
            for window in hub:
                self.desktop.minimize(window)
        elif self.view == "hub" and any(w.iconic for w in hub):
            # The window manager has not handled the last request yet.
            self.show_hub(parked=bool(self.app and self.app.parked))

    def watch_clients(self):
        """Free the machine when nobody is connected, the way the player has chosen."""
        now = time.monotonic()
        if now - self.checked < 1:
            return
        self.checked = now
        friend = self.app if self.app and self.app.friend and not self.app.stopping else None
        if friend:
            if any(guests.players()):
                friend.visited = now
            if now - friend.started > FRIEND_SECONDS or now - friend.visited > FRIEND_LEFT_SECONDS:
                print("[session] The friend has left the moment.")
                self.stop_app()
        # The health check connects for an instant. A player stays.
        self.seen_twice = self.seen_twice + 1 if self.somebody(now) else 0
        if self.seen_twice >= 2:
            self.present, self.alone_since = True, None
            self.wake()
            return
        if self.seen_twice:
            return
        self.present = False
        self.alone_since = self.alone_since or now
        app = self.app
        if not app or app.stopping or not app.window_seen:
            return
        alone, settings = now - self.alone_since, records.settings()
        if app.frozen and not settings["pause"]:
            self.wake()
        if settings["idle_minutes"] and alone >= settings["idle_minutes"] * 60:
            if app.profile.launcher and downloading():
                return
            print(f"[session] Nobody is connected since {settings['idle_minutes']} minutes.")
            self.stop_app()
        elif settings["pause"] and alone >= FREEZE_SECONDS and not app.frozen and app.app != "desktop":
            alive = processes.members(app.id)
            if app.profile.launcher:
                alive = processes.tree(pid for pid in alive if app.profile.game.search(processes.name(pid)))
            if alive:
                print(f"[session] Pausing {app.app}.")
                app.frozen = alive
                processes.freeze(alive)

    def somebody(self, now):
        """Whether there is a player. A page that is only open, such as the list of the games, is
        connected to the same port, and counts for a minute: a player opens it first."""
        connected = clients.connected()
        if connected == 0:
            self.page_since = None
            return False
        if connected is None or any(guests.players()):
            self.page_since = now
            return True
        self.page_since = self.page_since or now
        return now - self.page_since < PAGE_SECONDS

    def wake(self):
        if self.app and self.app.frozen:
            print(f"[session] Continuing {self.app.app}.")
            processes.thaw(self.app.frozen)
            self.app.frozen = set()

    def count_time(self, app, now):
        elapsed, app.counted = min(5.0, now - app.counted), now
        if app.window_seen and not app.frozen and not app.stopping:
            app.unsaved += elapsed
            if app.unsaved >= SAVE_SECONDS:
                self.save_activity(app)

    def keep_try(self, app):
        """The end of what a friend has played, for the player who has sent the moment."""
        if not app.friend or not app.moment or self.recorder.status()["replay"] < TRY_SECONDS:
            return
        folder = os.path.join(moments.folder(), app.moment["id"])
        # It was perhaps deleted meanwhile.
        if os.path.isdir(folder):
            self.recorder.save_clip(os.path.join(folder, moments.FILES["try"]), threading.Event())

    @staticmethod
    def remember_state(app):
        try:
            resume.closed(app.app, time.monotonic() - app.started, bool(app.stopping))
        except OSError as e:
            print(f"[session] Where the game was left is not known: {e}")

    @staticmethod
    def save_activity(app):
        if not app.window_seen or app.app.startswith(moments.PREFIX):
            return
        try:
            records.add_activity(app.app, time.time(), round(app.unsaved))
        except OSError as e:
            print(f"[session] The time played was not saved: {e}")
        app.unsaved = 0.0

    def watch_app(self, windows):
        app, now = self.app, time.monotonic()
        self.count_time(app, now)
        alive = processes.members(app.id)
        # A process cannot be recognized for an instant while it replaces itself (exec).
        if alive:
            app.gone_since = None
        elif app.gone_since is None:
            app.gone_since = now
        gone = not alive and now - app.gone_since >= GONE_SECONDS
        if app.stopping:
            waited = now - app.stopping
            if gone:
                failed, self.failed = self.failed, None
                return self.finish(failed)
            if waited > app.profile.stop_seconds:
                if waited > app.profile.stop_seconds + 4:
                    processes.kill(alive)
                elif not app.killed:
                    app.killed = True
                    processes.terminate(alive)
            return None
        if gone and app.app != "desktop":
            early = not app.window_seen and now - app.started < 30
            return self.finish(
                f"{app.app} closed before showing a window. Details are in {LOG_DIR}/{app.app}.log"
                if early else None)
        mine = self.app_windows(windows)
        app.profile.adjust(self, mine)
        app.windows = [w for w in mine if app.profile.accept(w) and (w.viewable or w.iconic)]
        shown = [w for w in app.windows if w.shown]
        if isinstance(app.profile, SteamGame):
            self.wait_for_game(app, alive)
        if app.app != "desktop":
            self.follow(app, shown, now)
            screen = self.desktop.size()
            if screen != self.screen:
                self.screen = screen
                for window in shown:
                    self.recover(window, screen)
        if app.windows:
            app.windowless_since = None
        elif app.window_seen and app.profile.windowless:
            names = [processes.name(pid) for pid in alive]
            if any(app.profile.game.search(name) for name in names):
                app.windowless_since = None
            elif app.windowless_since is None:
                app.windowless_since = now
            elif now - app.windowless_since > app.profile.patience(app, names):
                if app.origin:
                    return self.hand_back()
                print(f"[session] The windows of {app.app} were closed.")
                self.stop_app()
        return None

    def wait_for_game(self, app, alive):
        """Show that the game is starting between the last question of Steam and its first window."""
        app.own_window = app.own_window or any(not w.is_steam for w in app.windows)
        if app.windows:
            # Steam can ask more than one question.
            app.answered = False
        if app.own_window or app.windows or app.window_seen == app.answered:
            return
        running = any(app.profile.game.search(processes.name(pid)) for pid in alive)
        if running and app.window_seen:
            app.window_seen, app.answered = False, True
            self.show_hub()
        elif not running and app.answered:
            # It ended before it showed anything.
            app.window_seen, app.answered = True, False

    def follow(self, app, shown, now):
        """Show the application while it has a window on the screen, and the hub otherwise.
        Without this, minimizing or closing the last window leaves an empty screen."""
        for window in shown:
            self.place(window, app.windows)
        if not app.window_seen:
            if shown:
                app.window_seen = True
                print(f"[session] {app.app} is ready.")
                self.show_app()
            elif app.windows:
                self.desktop.activate(app.windows[-1])
            elif app.profile.start_seconds and now - app.started > app.profile.start_seconds:
                names = [processes.name(pid) for pid in processes.members(app.id)]
                if downloading() or any(app.profile.game.search(name) for name in names):
                    return
                self.failed = f"{app.app} did not start. Open {app.profile.family.title()} to see why."
                self.stop_app()
        elif self.view == "app":
            if shown:
                app.blank_since = None
                active = self.desktop.active_id()
                if any(w.id == active for w in shown):
                    app.focus = active
                elif not active:
                    # Keys and controllers go nowhere without an active window.
                    self.desktop.activate(shown[-1])
            elif app.blank_since is None:
                app.blank_since = now
            elif now - app.blank_since > BLANK_SECONDS:
                print(f"[session] {app.app} has no window on the screen, showing the hub.")
                self.show_hub(parked=True)
        elif app.parked and shown:
            self.show_app(shown[-1].id)

    def shutdown(self):
        self.guests.set(False)
        self.recorder.close()
        self.wake()
        if self.app:
            self.save_activity(self.app)
        for session_id in (self.app.id if self.app else None, self.hub_id):
            if session_id:
                processes.terminate(processes.members(session_id))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            processes.reap()
            left = set()
            for session_id in (self.app.id if self.app else None, self.hub_id):
                left |= processes.members(session_id) if session_id else set()
            if not left:
                return
            time.sleep(0.1)
        processes.kill(left)


def listen():
    if os.path.lexists(config.SESSION_SOCKET):
        os.unlink(config.SESSION_SOCKET)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(config.SESSION_SOCKET)
    os.chmod(config.SESSION_SOCKET, 0o600)
    server.listen(16)
    return server


def answer(connection, manager):
    with connection:
        connection.settimeout(1)
        try:
            data = b""
            while not data.endswith(b"\n") and len(data) < 65536:
                block = connection.recv(4096)
                if not block:
                    break
                data += block
            request = json.loads(data)
            reply = manager.handle(request) if isinstance(request, dict) else {"status": "error"}
        except (OSError, ValueError) as e:
            reply = {"status": "error", "error": str(e)}
        try:
            connection.sendall(json.dumps(reply).encode("utf-8") + b"\n")
        except OSError:
            pass


def wait_for_display():
    while not config.read_json(config.DISPLAY_FILE):
        time.sleep(0.2)


def main():
    wait_for_display()
    processes.become_subreaper()
    manager = Manager()
    manager.pad_mouse.start()

    def stop(*_):
        manager.quit = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server = listen()
    selector = selectors.DefaultSelector()
    selector.register(server, selectors.EVENT_READ)
    selector.register(manager.desktop, selectors.EVENT_READ)
    manager.start_hub()
    first = os.environ.get("LAUNCHER", "menu").strip().lower()
    if first not in ("", "menu", "hub"):
        result = manager.request_launch(first)
        if result["status"] != "ok":
            print(f"[session] LAUNCHER={first}: {result['error']}")
    try:
        while not manager.quit:
            settled = (manager.app and manager.app.window_seen and not manager.app.stopping
                       and manager.view == "app" and manager.app.blank_since is None)
            waiting = 0 if manager.desktop.drain() else IDLE_TICK if settled else TICK
            for key, _ in selector.select(waiting):
                if key.fileobj is server:
                    answer(server.accept()[0], manager)
                elif not manager.desktop.drain():
                    # Readable without an event: the connection to the X server is closed.
                    manager.desktop.size()
            try:
                manager.tick()
            except Exception:
                traceback.print_exc()
                # Fails when the X server is gone: start again with the next one. In any
                # other case, stopping here would also stop the game.
                manager.desktop.size()
                time.sleep(IDLE_TICK)
    finally:
        manager.shutdown()
