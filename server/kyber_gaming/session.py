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
import time
import traceback
import uuid

from . import config, gamepads, gpu, launchers, launchers_setup, processes
from .windows import HUB_CLASS, SHELL_CLASSES, Desktop

HUB_URL = f"http://127.0.0.1:{config.CONTROL_PORT}/hub/"
HUB_PROFILE = "/tmp/kyber-hub-profile"
LOG_DIR = "/tmp/kyber-logs"
GONE_SECONDS = 1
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

    def command(self, argv):
        return argv

    def prepare(self, manager):
        pass

    def stop_command(self):
        return None

    def adjust(self, manager, windows):
        pass

    def patience(self, app, names):
        """Seconds without a window, given the names of the running processes."""
        return self.windowless

    def accept(self, window):
        return not window.is_placeholder and window.kind in ("NORMAL", "DIALOG", "SPLASH")


class Steam(Profile):
    windowless = 10
    stop_seconds = 15
    # Steam itself runs in pressure-vessel too, so that name says nothing about games.
    game = re.compile(r"SteamLaunch AppId=|/reaper ")

    def command(self, argv):
        options = os.environ.get("STEAM_CEF_OPTS", "-no-cef-sandbox").split()
        if os.environ.get("STEAM_GPU_WEBVIEWS", "auto").strip().lower() != "on":
            # Big Picture is black without it, with NVIDIA and with software rendering.
            options.append("-cef-disable-gpu-compositing")
        return ["/usr/local/bin/kyber-gaming", "run-steam", *argv, *(o for o in options if o not in argv)]

    def prepare(self, manager):
        launchers_setup.clean_steam_locks()
        launchers_setup.configure_steam(manager.owner)

    def stop_command(self):
        return ["/usr/games/steam", "-shutdown"]

    def accept(self, window):
        popup = window.is_steam and re.search(r"special offers|notification|news", window.title, re.I)
        return super().accept(window) and not popup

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

    def adjust(self, manager, windows):
        self.settle(manager, windows)
        if any(self.accept(w) and w.viewable for w in windows):
            for window in windows:
                if window.is_placeholder and window.viewable:
                    manager.desktop.unmap(window)


class Heroic(Profile):
    windowless = 8
    stop_seconds = 8
    game = re.compile(r"wineserver|/proton |legendary|gogdl|nile|umu-run", re.I)

    def command(self, argv):
        return argv if "--no-sandbox" in argv else argv + ["--no-sandbox"]

    def prepare(self, manager):
        launchers_setup.configure_heroic(manager.owner, manager.desktop.size())


class Browser(Profile):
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


class RetroArch(Profile):
    fullscreen = True

    def command(self, argv):
        return argv if "--fullscreen" in argv else argv + ["--fullscreen"]


class DesktopMode(Profile):
    windowless = None


PROFILES = {
    "steam": Steam, "steam-bigpicture": BigPicture, "heroic": Heroic, "browser": Browser,
    "retroarch": RetroArch, "desktop": DesktopMode,
}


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


class Manager:
    current = None

    def __init__(self):
        Manager.current = self
        self.desktop = Desktop(config.DISPLAY)
        self.owner = (os.getuid(), os.getgid())
        self.app = None
        self.view = "hub"
        self.next = None
        self.error = None
        self.hub_id = None
        self.hub_started = 0.0
        self.hub_failures = 0
        self.placed = set()
        self.home = gamepads.HomeCombo()
        self.quit = False
        os.makedirs(LOG_DIR, exist_ok=True)

    # --- Processes ----------------------------------------------------

    def environment(self, session_id):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AUTH_PASSWORD", "LD_LIBRARY_PATH")}
        env.update(gpu.session_env(gpu.load_report(), gpu.active_display()))
        env.update({
            processes.MARKER: session_id, "HOME": config.HOME, "USER": config.GAMER,
            "PATH": launchers.SEARCH_PATH, "XCURSOR_SIZE": "24", "XDG_CURRENT_DESKTOP": "openbox"})
        return env

    def spawn(self, argv, session_id, log):
        path = os.path.join(LOG_DIR, f"{log}.log")
        with open(path, "ab") as out:
            if out.tell() > 5_000_000:
                out.truncate(0)
            out.write(f"\n--- {time.strftime('%F %T')} {argv[0]}\n".encode())
            out.flush()
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                     env=self.environment(session_id), cwd=config.HOME, start_new_session=True)
        processes.track(session_id, child.pid)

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
        if action == "hub":
            self.show_hub()
        elif action == "resume":
            if not self.app or self.app.stopping:
                return {"status": "error", "error": "Nothing is running"}
            self.show_app()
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
            "next": self.next, "seconds": round(time.monotonic() - app.started) if app else 0,
            "error": self.error}

    def request_launch(self, app, restart=False):
        argv = [] if app == "desktop" else launchers.command(app)
        if argv is None:
            return {"status": "error", "error": f"'{app}' is unknown or not installed"}
        self.error = None
        if self.app and not self.app.stopping:
            if self.app.app == app and not restart:
                self.next = None
                self.show_app()
                return {"status": "ok", **self.status()}
            self.next = app
            self.show_hub()
            self.stop_app()
        elif self.app:
            self.next = app
        else:
            self.launch(app)
        return {"status": "ok", **self.status()}

    def launch(self, app):
        profile = PROFILES.get(app, Profile)()
        self.app = Session(app, profile)
        self.placed.clear()
        print(f"[session] Starting {app}.")
        try:
            profile.prepare(self)
        except Exception as e:
            print(f"[session] Preparing {app} failed: {type(e).__name__}: {e}")
        try:
            if app == "desktop":
                self.spawn(["tint2"], self.app.id, "desktop")
                self.spawn(["pcmanfm", "--desktop"], self.app.id, "desktop")
                self.app.window_seen = True
                self.show_app()
            else:
                self.spawn(profile.command(launchers.command(app)), self.app.id, app)
        except OSError as e:
            self.finish(f"{app} could not be started: {e}")

    def stop_app(self):
        app = self.app
        if not app or app.stopping:
            return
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
        self.app = None
        upcoming, self.next = self.next, None
        if upcoming:
            self.launch(upcoming)
        else:
            self.show_hub()

    # --- Windows ----------------------------------------------------------

    @staticmethod
    def is_hub(window):
        return HUB_CLASS in window.wm_class

    def app_windows(self, windows):
        return [w for w in windows if not self.is_hub(w) and w.kind not in ("DESKTOP", "DOCK")
                and not SHELL_CLASSES & set(w.wm_class.split())]

    def show_hub(self):
        windows = self.desktop.list()
        if self.view == "app" and self.app:
            self.app.focus = self.desktop.active_id()
        self.view = "hub"
        for window in windows:
            if self.is_hub(window):
                self.desktop.activate(window)
                self.desktop.set_state(window, True, "FULLSCREEN")

    def show_app(self):
        self.view = "app"
        windows = self.desktop.list()
        for window in windows:
            if self.is_hub(window):
                self.desktop.minimize(window)
        candidates = [w for w in self.app_windows(windows) if self.app.profile.accept(w)]
        if candidates:
            focused = next((w for w in candidates if w.id == self.app.focus), candidates[-1])
            self.desktop.activate(focused)

    def close_window(self):
        active = self.desktop.active_id()
        for window in self.app_windows(self.desktop.list()):
            if window.id == active:
                self.desktop.close(window)

    def place(self, window):
        """Fill the screen once with a new main window."""
        if window.id in self.placed or window.kind != "NORMAL" or window.transient:
            return
        self.placed.add(window.id)
        if self.app.profile.fullscreen:
            self.desktop.set_state(window, True, "FULLSCREEN")
        else:
            self.desktop.set_state(window, True, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")

    # --- Main loop ----------------------------------------------------------

    def tick(self):
        processes.reap()
        windows = self.desktop.list()
        hub = [w for w in windows if self.is_hub(w)]
        if not hub and not (self.hub_id and time.monotonic() - self.hub_started < 15
                            and processes.members(self.hub_id)):
            if self.hub_id:
                processes.kill(processes.members(self.hub_id))
            self.start_hub()
        if self.view == "app" and self.home.triggered():
            self.show_hub()
            return
        if self.app:
            self.watch_app(windows)
        # A hub that has just started must not cover a running application.
        if self.view == "app" and self.app and any(not w.iconic for w in hub):
            for window in hub:
                self.desktop.minimize(window)
        elif self.view == "hub" and any(w.iconic for w in hub):
            self.show_hub()

    def watch_app(self, windows):
        app, now = self.app, time.monotonic()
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
                return self.finish()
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
        visible = [w for w in mine if app.profile.accept(w) and (w.viewable or w.iconic)]
        if visible:
            app.windowless_since = None
            for window in visible:
                if window.viewable:
                    self.place(window)
            if not app.window_seen:
                app.window_seen = True
                print(f"[session] {app.app} is ready.")
                self.show_app()
        elif app.window_seen and app.profile.windowless:
            names = [processes.name(pid) for pid in alive]
            if any(app.profile.game.search(name) for name in names):
                app.windowless_since = None
            elif app.windowless_since is None:
                app.windowless_since = now
            elif now - app.windowless_since > app.profile.patience(app, names):
                print(f"[session] The windows of {app.app} were closed.")
                self.stop_app()
        return None

    def shutdown(self):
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

    def stop(*_):
        manager.quit = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server = listen()
    selector = selectors.DefaultSelector()
    selector.register(server, selectors.EVENT_READ)
    manager.start_hub()
    first = os.environ.get("LAUNCHER", "menu").strip().lower()
    if first not in ("", "menu", "hub"):
        result = manager.request_launch(first)
        if result["status"] != "ok":
            print(f"[session] LAUNCHER={first}: {result['error']}")
    try:
        while not manager.quit:
            settled = manager.app and manager.app.window_seen and not manager.app.stopping and manager.view == "app"
            for _ in selector.select(IDLE_TICK if settled else TICK):
                answer(server.accept()[0], manager)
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
