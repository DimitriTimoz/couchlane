#!/usr/bin/python3
"""Test of a running container. Runs inside it, as the gamer user. See run.sh."""

import array
import base64
import contextlib
import hashlib
import hmac
import json
import math
import os
import resource
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib

sys.path.insert(0, "/opt/kyber/server")
from couchlane import config  # noqa: E402
from couchlane.windows import HUB_CLASS, Desktop  # noqa: E402

CONTROL = f"https://127.0.0.1:{config.CONTROL_PORT}"
STREAM = f"https://127.0.0.1:{config.STREAM_PORT}"
TLS = ssl._create_unverified_context()
desktop = Desktop(config.DISPLAY)
token = None


def request(url, body=None, method=None, authorization=None, data=None):
    data = json.dumps(body).encode() if body is not None else data
    headers = {"Content-Type": "application/json"}
    if authorization:
        headers["Authorization"] = authorization
    try:
        with urllib.request.urlopen(
                urllib.request.Request(url, data, headers, method=method), context=TLS, timeout=30) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def api(path, body=None):
    code, data = request(CONTROL + path, body, authorization=f"Bearer {token}")
    return code, json.loads(data)


def session(action, **values):
    code, reply = api("/api/session", {"action": action, **values})
    assert code == 200, (code, reply)
    return reply


def until(condition, text, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.25)
    raise AssertionError(f"{text}. Session: {api('/api/session')[1]}, windows: "
                         f"{[(w.wm_class, w.title, w.iconic, w.width) for w in desktop.list()]}")


@contextlib.contextmanager
def client():
    """Stay connected to the stream, like a player."""
    over = threading.Event()

    def connect():
        while not over.is_set():
            with socket.create_connection(("127.0.0.1", config.STREAM_PORT)) as one, \
                    socket.create_connection(("127.0.0.1", config.STREAM_PORT)):
                one.settimeout(2)
                try:
                    one.recv(1)
                except OSError:
                    pass
    thread = threading.Thread(target=connect, daemon=True)
    thread.start()
    try:
        yield
    finally:
        over.set()
        thread.join()


@contextlib.contextmanager
def played_by(name):
    """Stand in for the input service that Kyber starts for each player."""
    process = subprocess.Popen(["bash", "-c", f"exec -a '{name}' sleep 600"])
    try:
        yield
    finally:
        process.kill()
        process.wait()


def windows(name):
    return [w for w in desktop.list() if name in w.wm_class]


def in_front(name):
    return any(w.id == desktop.active_id() for w in windows(name))


def hub_minimized():
    return bool(windows(HUB_CLASS)) and all(w.iconic for w in windows(HUB_CLASS))


def state():
    return api("/api/session")[1]["state"]


def jwt(key):
    def encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
    now = int(time.time())
    claims = {"aud": "kyber", "sub": "gamer", "iat": now, "exp": now + 600}
    text = f"{encode(b'{\"alg\":\"HS256\",\"typ\":\"JWT\"}')}.{encode(json.dumps(claims).encode())}"
    return f"{text}.{encode(hmac.new(key, text.encode(), hashlib.sha256).digest())}"


def test_logins():
    global token
    code, reply = request(CONTROL + "/api/auth/login", {"user": "gamer", "password": sys.argv[1]})
    assert code == 200, reply
    token = json.loads(reply)["token"]
    login = STREAM + "/session/login"
    assert request(login, {}, authorization=f"Bearer {token}")[0] == 200
    # Kyber accepts tokens signed with this public key unless another one is configured.
    forged = "Bearer " + jwt(b"kyber-authentication-development-key")
    assert request(login, {}, authorization=forged)[0] == 401
    assert request(CONTROL + "/api/session", authorization=forged)[0] == 401
    assert request(CONTROL + "/api/session")[0] == 401


def test_a_guest_only_gets_the_stream():
    login = STREAM + "/session/login"
    code, invitation = api("/api/guests", {"active": True})
    assert code == 200 and invitation["active"], invitation
    guest = f"Bearer {invitation['token']}"
    assert request(login, {}, authorization=guest)[0] == 200
    for path in ("/api/session", "/api/roms/browse", "/api/guests"):
        assert request(CONTROL + path, authorization=guest)[0] == 401, path
    assert request(CONTROL + "/api/session", {"action": "hub"}, authorization=guest)[0] == 401
    assert not os.path.exists("/run/kyber/guest-play"), "A guest could use the hub"
    assert not api("/api/guests", {"active": False})[1]["active"]
    assert request(login, {}, authorization=guest)[0] == 401, "The invitation did not end"


def test_hub_is_shown():
    until(lambda: in_front(HUB_CLASS), "The hub is not in front", 90)


def test_no_legacy_fullscreen():
    """Without a RandR output, SDL 2 games use XF86VidMode when it exists, and may never be shown."""
    query = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, check=True).stdout
    if " connected" not in query:
        info = subprocess.run(["xdpyinfo"], capture_output=True, text=True, check=True).stdout
        assert "VidMode" not in info


def test_no_core_dumps():
    pid = int(subprocess.run(["pgrep", "-ox", "openbox"], capture_output=True, text=True, check=True).stdout)
    assert resource.prlimit(pid, resource.RLIMIT_CORE) == (0, 0)


def test_launch_resume_and_stop():
    session("launch", app="one")
    until(lambda: in_front("one") and hub_minimized(), "The application is not in front")
    assert windows("one")[0].width == desktop.size()[0], "The window is not maximized"
    pid = processes_of("one")
    session("hub")
    until(lambda: in_front(HUB_CLASS), "The hub did not come back")
    assert processes_of("one") == pid, "Going back to the hub restarted the application"
    session("launch", app="one")
    until(lambda: in_front("one"), "The application was not resumed")
    assert processes_of("one") == pid, "Resuming restarted the application"
    session("stop")
    until(lambda: state() == "idle" and in_front(HUB_CLASS), "The application did not stop")
    assert not processes_of("one")


def pids(pattern):
    return subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()


def processes_of(name):
    return pids(f"window.py {name}")


def test_script_that_replaces_itself():
    session("launch", app="wrapped")
    until(lambda: in_front("wrapped"), "The application was lost while its script was starting")
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_controller_returns_to_the_hub():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    controller = subprocess.Popen([os.path.join(os.path.dirname(__file__), "controller.py")])
    try:
        until(lambda: in_front(HUB_CLASS), "Holding Select and Start did not show the hub", 15)
        assert state() == "running", "The application did not stay open"
    finally:
        controller.kill()
        controller.wait()
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_keyboard_and_mouse():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    root = desktop.root
    before = root.query_pointer()
    script = os.path.join(os.path.dirname(__file__), "keyboard_mouse.py")
    device = subprocess.Popen([script], stdout=subprocess.PIPE, text=True)
    try:
        device.stdout.readline()
        time.sleep(1)
        with open("/tmp/kyber-test-events", encoding="utf-8") as f:
            events = [tuple(line.split()[:2]) for line in f]
        # evdev codes plus 8: A is 30, left Shift 42.
        expected = [("key+", "50"), ("key+", "38"), ("key-", "38"), ("key-", "50"),
                    ("button+", "1"), ("button-", "1"), ("button+", "3"), ("button-", "3"),
                    ("button+", "4"), ("button-", "4"), ("button+", "5"), ("button-", "5")]
        assert [e for e in events if e in expected] == expected, events
        after = root.query_pointer()
        moved = after.root_x - before.root_x, after.root_y - before.root_y
        assert moved == (-120, -70), moved
    finally:
        device.kill()
        device.wait()
    # The held key is released with the device.
    time.sleep(1.5)
    assert not any(desktop.display.query_keymap()), "A key stayed pressed"
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_controller_as_a_mouse():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    pad = subprocess.Popen([os.path.join(os.path.dirname(__file__), "pad_mouse.py")],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def play(command):
        pad.stdin.write(command + "\n")
        pad.stdin.flush()
        assert pad.stdout.readline().strip() == command

    def events():
        with open("/tmp/kyber-test-events", encoding="utf-8") as f:
            return [tuple(line.split()[:2]) for line in f]

    def pointer():
        return any("kyber-pointer" in (w.get_wm_class() or ()) for w in desktop.root.query_tree().children)
    try:
        time.sleep(4)
        play("click")
        time.sleep(1)
        assert not events(), "The controller is a mouse without being asked to"
        assert session("mouse", enabled=True)["mouse"]
        time.sleep(3)
        before = desktop.root.query_pointer()
        play("right")
        after = desktop.root.query_pointer()
        assert after.root_x - before.root_x > 100 and after.root_y == before.root_y, (before.root_x, after.root_x)
        assert pointer(), "The pointer is not drawn"
        play("click")
        play("escape")
        time.sleep(1)
        assert events() == [("button+", "1"), ("button-", "1"), ("key+", "9"), ("key-", "9")], events()
        until(lambda: not pointer(), "The pointer stays on the screen", 8)
        session("menu")
        until(lambda: in_front(HUB_CLASS), "The menu did not open")
        time.sleep(2)
        play("click")
        until(lambda: in_front("one"), "The hub does not receive the controller anymore", 10)
    finally:
        pad.kill()
        pad.wait()
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_videos():
    def length(name):
        libraries = "/opt/kyber/lib:/opt/kyber/lib/x86_64-linux-gnu:/opt/kyber/lib64"
        out = subprocess.run(["/opt/kyber/bin/ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json",
                              os.path.join(config.GAMES_DIR, "captures", name)], capture_output=True, text=True,
                             env={**os.environ, "LD_LIBRARY_PATH": libraries}, check=True).stdout
        return {s["codec_type"]: float(s["duration"]) for s in json.loads(out)["streams"]}

    def videos():
        return [c["name"] for c in api("/api/captures")[1]["captures"] if c["video"]]

    def press(seconds):
        time.sleep(seconds)
        session("menu")
        until(lambda: in_front(HUB_CLASS), "The menu did not open")
        time.sleep(2)

    old = set(videos())
    with client():
        until(lambda: api("/api/session")[1]["connected"], "The client is not noticed", 10)
        session("launch", app="one")
        until(lambda: in_front("one"), "The application is not in front")
        assert session("record", enabled=True)["video"]["recording"]
        press(5)
        session("resume")
        press(4)
        session("record", enabled=False)
        until(lambda: len(videos()) == len(old) + 1, "The video was not saved", 30)
        name = (set(videos()) - old).pop()
        found = length(name)
        # Two pieces, without the time spent in the menu.
        assert 7 < found["video"] < 12 and abs(found["video"] - found["audio"]) < 1, found
        assert request(f"{CONTROL}/api/captures/file?name={name}&poster=1", authorization=f"Bearer {token}")[0] == 200
        assert api("/api/captures/delete", {"name": name})[0] == 200
        assert api("/api/settings", {"replay": True})[0] == 200
        session("resume")
        press(6)
        assert session("save-replay")["status"] == "ok"
        until(lambda: len(videos()) == len(old) + 1, "The last minute was not saved", 30)
        name = (set(videos()) - old).pop()
        assert 4 < length(name)["video"] < 9, length(name)
        assert api("/api/captures/delete", {"name": name})[0] == 200
        assert api("/api/settings", {"replay": False})[0] == 200
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_minimized_application():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    desktop.minimize(windows("one")[0])
    until(lambda: in_front(HUB_CLASS), "The screen stays empty after the last window is minimized", 10)
    reply = api("/api/session")[1]
    assert reply["state"] == "running" and reply["background"] and reply["windows"][0]["minimized"], reply
    session("resume")
    until(lambda: in_front("one") and hub_minimized(), "The minimized window did not come back", 10)
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_several_windows():
    session("launch", app="panels")
    until(lambda: windows("panel panel"), "The panel did not open")
    time.sleep(2)
    panel = windows("panel panel")[0]
    assert (panel.x, panel.y, panel.width, panel.height) == (200, 150, 300, 200), \
        (panel.x, panel.y, panel.width, panel.height)
    assert desktop.list()[-1].id == panel.id, "The game in full screen hides its panel"
    listed = api("/api/session")[1]["windows"]
    assert len(listed) == 2, listed
    session("resume", window=windows("panels")[0].id)
    until(lambda: in_front("panels"), "The chosen window is not in front")
    session("next-window")
    until(lambda: in_front("panel panel"), "The next window is not in front")
    session("hub")
    until(lambda: in_front(HUB_CLASS), "The hub did not come back")
    assert api("/api/session")[1]["preview"], "There is no preview"
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_menu_text_and_screenshot():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    session("menu")
    until(lambda: in_front(HUB_CLASS), "The quick menu is not shown")
    assert api("/api/session")[1]["menu"]
    # Asked from the menu, both act on the application behind it.
    code, reply = api("/api/text", {"text": "aB\u00e9"})
    assert code == 200, reply
    until(lambda: in_front("one"), "Typing did not go back to the application")
    time.sleep(0.5)
    with open("/tmp/kyber-test-events", encoding="utf-8") as f:
        pressed = [line for line in f if line.startswith("key+")]
    assert len(pressed) >= 4, pressed
    assert not any(desktop.display.query_keymap()), "A key stayed pressed"
    session("menu")
    until(lambda: in_front(HUB_CLASS), "The quick menu is not shown again")
    code, reply = api("/api/captures", {})
    assert code == 200 and reply["name"].startswith("one_"), reply
    until(lambda: in_front(HUB_CLASS), "The quick menu did not come back after the screenshot")
    assert api("/api/captures/delete", {"name": reply["name"]})[0] == 200
    session("resume")
    until(lambda: in_front("one"), "The application did not come back")
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_frame_limit():
    def work():
        """Processor time that the game uses in two seconds."""
        def ticks():
            with open(f"/proc/{pids('vkcube')[0]}/stat", encoding="utf-8") as f:
                return sum(map(int, f.read().rpartition(")")[2].split()[11:13]))
        before = ticks()
        time.sleep(2)
        return ticks() - before

    def limit(**values):
        code, reply = api("/api/library/performance", {"id": "cube", **values})
        assert code == 200, reply
        time.sleep(2.5)

    session("launch", app="cube")
    # Its window has no name to look for.
    until(lambda: api("/api/session")[1]["view"] == "app", "The game is not shown")
    until(lambda: os.path.exists("/run/kyber/guest-play"), "A guest could not play along")
    time.sleep(1)
    free = work()
    limit(fps=30, overlay=True)
    assert api("/api/session")[1]["performance"] == {"fps": 30, "overlay": True}
    limited = work()
    assert limited < free * 0.7, f"The frame limit changes nothing: {free}, then {limited}"
    limit(fps=0, overlay=False)
    assert work() > limited * 1.3, "The limit was not removed"
    session("stop")
    until(lambda: state() == "idle", "The game did not stop")
    assert api("/api/library/performance", {"id": "retroarch", "fps": 30})[0] == 400


def test_microphone():
    sound = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}

    def pactl(*words):
        return subprocess.run(["pactl", *words], capture_output=True, text=True, check=True, env=sound).stdout.strip()

    def loudest():
        """What a game hears in half a second."""
        with subprocess.Popen(["parec", "--format=s16le", "--rate=48000", "--channels=1", "--latency-msec=20"],
                              stdout=subprocess.PIPE, env=sound) as recorder:
            data = recorder.stdout.read(48000)
            recorder.kill()
        return max(map(abs, array.array("h", data)))

    def speak():
        while not finished.is_set():
            code, reply = request(f"{CONTROL}/api/microphone?rate=48000", authorization=f"Bearer {token}", data=tone)
            answers.append((code, reply))
            time.sleep(0.05)

    assert pactl("get-default-source") == "KyberMicrophone"
    assert pactl("get-default-sink") == "KyberAudioSink", "Games would play into the microphone"
    assert loudest() < 100, "The microphone is not silent"
    tone = array.array("h", [round(16000 * math.sin(i * math.tau / 48)) for i in range(2400)]).tobytes()
    finished, answers = threading.Event(), []
    speaker = threading.Thread(target=speak)
    speaker.start()
    try:
        until(lambda: loudest() > 5000, "Nothing is heard", 10)
    finally:
        finished.set()
        speaker.join()
    assert all(code == 200 for code, _ in answers), answers
    until(lambda: not pids("pacat"), "The microphone stays open", 15)


def test_pause_without_a_client():
    def frozen():
        with open(f"/proc/{processes_of('one')[0]}/stat", encoding="ascii") as f:
            return f.read().rpartition(")")[2].split()[0] == "T"

    assert api("/api/settings", {"pause": True})[0] == 200
    session("launch", app="one")
    until(lambda: api("/api/session")[1]["paused"] and frozen(), "The application was not paused", 75)
    assert api("/api/settings", {"pause": False})[0] == 200
    until(lambda: not api("/api/session")[1]["paused"] and not frozen(), "The application stays paused", 10)
    session("stop")
    until(lambda: state() == "idle", "The application did not stop")


def test_saves():
    code, reply = api("/api/saves")
    assert code == 200 and reply["available"], reply
    # A backup starts by itself after each application. The list of games is downloaded once.
    until(lambda: not api("/api/saves")[1]["running"], "The backup does not end", 180)
    folder = os.path.join(config.GAMES_DIR, "retroarch/saves")
    os.makedirs(folder, exist_ok=True)
    save = os.path.join(folder, "kyber-test.srm")
    with open(save, "w", encoding="ascii") as f:
        f.write("first")
    assert api("/api/saves/backup", {})[0] == 200
    until(lambda: not api("/api/saves")[1]["running"], "The backup does not end", 180)
    reply = api("/api/saves")[1]
    entry = next((g for g in reply["saves"] if g["game"] == "RetroArch"), None)
    assert entry, reply
    with open(save, "w", encoding="ascii") as f:
        f.write("lost")
    code, reply = api("/api/saves/restore", {"game": "RetroArch", "id": entry["backups"][0]["id"]})
    assert code == 200, reply
    with open(save, encoding="ascii") as f:
        assert f.read() == "first", "The save was not restored"
    os.unlink(save)


def test_switch():
    session("launch", app="one")
    until(lambda: in_front("one"), "The first application is not in front")
    session("launch", app="two")
    until(lambda: in_front("two") and not processes_of("one"), "The second application did not replace the first")


def test_close_button():
    session("close-window")
    until(lambda: state() == "idle" and in_front(HUB_CLASS), "Closing the window did not end the session")


def test_application_that_ignores_requests():
    session("launch", app="stubborn")
    until(lambda: in_front("stubborn"), "The application is not in front")
    session("stop")
    until(lambda: state() == "idle", "The application was not killed")


def test_crash():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    for pid in processes_of("one"):
        os.kill(int(pid), signal.SIGKILL)
    until(lambda: state() == "idle" and in_front(HUB_CLASS), "The hub did not come back after a crash")


def test_errors():
    session("launch", app="broken")
    until(lambda: api("/api/session")[1]["error"], "A failed start is not reported")
    for app in ("absent", "unknown", ""):
        code, reply = api("/api/session", {"action": "launch", "app": app})
        assert code >= 400 and reply["error"], (app, code, reply)


def test_hub_restarts():
    session("launch", app="one")
    until(lambda: in_front("one"), "The application is not in front")
    old = pids("class=KyberHub")
    for pid in old:
        os.kill(int(pid), signal.SIGKILL)
    until(lambda: windows(HUB_CLASS) and set(pids("class=KyberHub")) - set(old), "The hub did not restart", 90)
    until(lambda: in_front("one") and hub_minimized(), "The new hub covers the application")
    session("stop")
    until(lambda: in_front(HUB_CLASS), "The hub did not come back")


def test_resize():
    for width, height, rate in ((1280, 720, 60), (2560, 1440, 60), (1512, 982, 120), (1920, 1080, 60)):
        code, reply = api("/api/resize", {"width": width, "height": height, "rate": rate})
        assert code == 200, reply
        until(lambda: desktop.size() == (width, height), f"The display is not {width}x{height}")
        until(lambda: windows(HUB_CLASS)[0].width == width, "The hub does not fill the display")


def test_browser_is_stopped():
    session("launch", app="browser")
    until(lambda: in_front("google-chrome"), "Chrome is not in front")
    # Chrome erases its environment, so this waits for it.
    time.sleep(3)
    session("stop")
    until(lambda: state() == "idle", "Chrome did not stop")
    assert not pids("chrome/chrome .*about:blank"), "Chrome is still running"


def test_real_applications():
    for app, name in (("browser", "google-chrome"), ("retroarch", "retroarch"), ("desktop", "pcmanfm")):
        session("launch", app=app)
        until(lambda: windows(name) and hub_minimized(), f"{app} did not start", 120)
        session("stop")
        until(lambda: state() == "idle" and in_front(HUB_CLASS), f"{app} did not stop", 60)


# A program for the NES made for this test: it fills the screen with green.
NES_GAME = (
    b"NES\x1a\x01\x01" + bytes(10)
    + (bytes.fromhex("78d8a2ff9a 2c022010fb 2c022010fb a93f8d0620 a9008d0620 a92a8d0720 a93f8d0620 a9008d0620 4c28c0")
       .ljust(0x3FFA, b"\xea") + bytes.fromhex("00c000c000c0"))
    + bytes(0x2000))


def test_console_game():
    path = os.path.join(config.ROMS_DIR, "nes/Green Screen (World).nes")
    with open(path, "wb") as f:
        f.write(NES_GAME)

    def listed():
        return [g for g in api("/api/library")[1]["games"] if g["name"] == "Green Screen"]

    def middle():
        picture = desktop.picture(320)
        if not picture:
            return 0, 0, 0
        width, height, rows = picture
        return tuple(rows[height // 2][width // 2 * 3:][:3])
    try:
        until(listed, "The game is not in the library")
        game = listed()[0]
        assert (game["store"], game["launcher"]) == ("nes", "retroarch"), game
        session("launch", app=game["id"])
        until(lambda: windows("retroarch") and hub_minimized(), "The game did not start", 60)
        until(lambda: middle()[1] > 100 > max(middle()[0], middle()[2]), f"The game is not shown: {middle()}", 20)
        session("stop")
        until(lambda: state() == "idle" and in_front(HUB_CLASS), "The game did not stop")
    finally:
        os.unlink(path)


# Another one, which counts its pictures at 0x10 in memory. It keeps a copy in the save of the cartridge.
COUNTER_GAME = (
    b"NES\x1a\x01\x01\x02" + bytes(9)
    + (bytes.fromhex("78d8a2ff9a 2c022010fb 2c022010fb 2c022010fb e610d002e611 a5108d0060 a5118d0160 4c0fc0")
       .ljust(0x3FFA, b"\xea") + bytes.fromhex("00c000c000c0"))
    + bytes(0x2000))


def test_moments():
    """A moment continues from its exact picture, and the player keeps their progress."""
    path = os.path.join(config.ROMS_DIR, "nes/Counter (World).nes")
    player = [os.path.join(config.GAMES_DIR, "retroarch", name) for name in ("states", "saves", "config/retroarch.cfg")]
    with open(path, "wb") as f:
        f.write(COUNTER_GAME)

    def files():
        """States, saves, and the settings that matter here."""
        found = {}
        for base in player:
            for full in [base] if os.path.isfile(base) else [os.path.join(r, n) for r, _, names in os.walk(base) for n in names]:
                if full.endswith(".cfg") or "Counter" in full:
                    with open(full, "rb") as f:
                        found[full] = f.read()
        return found

    def save():
        code, reply = api("/api/moments", {})
        assert code == 200, reply
        until(lambda: not session_state()["moment"]["saving"], "The moment is not saved", 30)
        assert session_state()["moment"]["last"], session_state()["moment"]
        return session_state()["moment"]["last"]

    def session_state():
        return api("/api/session")[1]

    def pictures(moment):
        with open(os.path.join(config.GAMES_DIR, "moments", moment, "state"), "rb") as f:
            data = f.read()
        if data.startswith(b"#RZIPv"):
            # Pieces compressed one by one, each after its size.
            data, packed = b"", data[20:]
            while packed:
                size = int.from_bytes(packed[:4], "little")
                data, packed = data + zlib.decompress(packed[4:4 + size]), packed[4 + size:]
        start = data.index(b"RAM\0") + 9 + 0x10
        return int.from_bytes(data[start:start + 2], "little")

    def shared(address, key, body=None):
        code, data = request(CONTROL + address, body, authorization=f"Moment {key}")
        return code, json.loads(data)
    made = []
    api("/api/settings", {"replay": True})
    # The video is only kept while somebody is connected.
    connection = contextlib.ExitStack()
    connection.enter_context(client())
    try:
        until(lambda: [g for g in api("/api/library")[1]["games"] if g["name"] == "Counter"], "The game is not in the library")
        game = next(g for g in api("/api/library")[1]["games"] if g["name"] == "Counter")
        session("launch", app=game["id"])
        until(lambda: windows("retroarch") and hub_minimized(), "The game did not start", 60)
        time.sleep(8)
        made.append(save())
        assert pictures(made[0]) > 200, pictures(made[0])
        # A moment taken in the menu is what was on the screen before it.
        session("menu")
        time.sleep(6)
        made.append(save())
        assert pictures(made[1]) - pictures(made[0]) < 60 * 5, [pictures(m) for m in made]
        clip = next(m for m in api("/api/moments")[1]["moments"] if m["id"] == made[0])
        assert clip["clip"] and clip["picture"], clip
        video = os.path.join(config.GAMES_DIR, "moments", made[0], "clip.mp4")
        with open(video, "rb") as f:
            # The height, in the header of the track: 16.16, after the width.
            data = f.read()
        track = data.index(b"tkhd") + 4
        assert int.from_bytes(data[track + 80:track + 82], "big") == 720, "The video of a moment is not small"
        session("stop")
        until(lambda: state() == "idle", "The game did not stop")
        before = files()
        assert b"notification_show_save_state = \"false\"" not in b"".join(before.values())
        assert any(name.endswith(".srm") for name in before) and not any(name.endswith(".state") for name in before), list(before)
        begin = time.monotonic()
        assert api("/api/moments/play", {"id": made[0]})[0] == 200
        until(lambda: windows("retroarch") and hub_minimized(), "The moment did not start", 60)
        time.sleep(2)
        made.append(save())
        passed = pictures(made[2]) - pictures(made[0])
        assert 0 < passed < 62 * (time.monotonic() - begin), passed
        session("stop")
        until(lambda: state() == "idle", "The moment did not stop")
        assert files() == before, "Playing a moment changed the files of the player"

        # The game goes on where it was closed, and starts again when it is asked to.
        assert next(g for g in api("/api/library")[1]["games"] if g["id"] == game["id"])["resumes"]
        for restart in (False, True):
            session("launch", app=game["id"], restart=restart)
            until(lambda: windows("retroarch") and hub_minimized(), "The game did not start again", 60)
            time.sleep(1)
            made.append(save())
            assert (pictures(made[-1]) > pictures(made[1])) != restart, [restart, *map(pictures, made)]
            session("stop")
            until(lambda: state() == "idle", "The game did not stop")
        before = files()

        key = api("/api/moments/share", {"id": made[0], "active": True})[1]["key"]
        assert shared("/api/shared", key)[1]["video"]
        # Forgotten since another evening, it does not keep a friend away.
        api("/api/guests", {"active": True})
        with played_by("kynputserver"):
            assert shared("/api/shared/play", key, {})[0] == 409, "A friend took the screen of the player"
        # An open page is connected too, and nobody plays in it.
        assert session_state()["connected"]
        code, reply = shared("/api/shared/play", key, {})
        assert code == 200 and reply["token"], reply
        assert shared("/api/shared/play", key, {})[0] == 200, "The friend cannot come back"
        until(lambda: shared("/api/shared", key)[1]["ready"], "The moment is never ready", 60)
        invited, data = request(CONTROL + "/api/invited", None, authorization=f"Bearer {reply['token']}")
        assert invited == 200 and json.loads(data)["name"] == "Counter", data
        with played_by("kynputserver --guest"):
            until(lambda: os.path.exists("/run/kyber/guest-play"), "The friend cannot play", 60)
            time.sleep(35)
            assert state() == "running", "The moment ended while the friend played"
        until(lambda: state() == "idle", "The server waits for a friend who has left", 60)
        until(lambda: not os.path.exists("/run/kyber/invitation"), "The friend can still come back")
        assert files() == before, "A friend changed the files of the player"
        until(lambda: next(m for m in api("/api/moments")[1]["moments"] if m["id"] == made[0])["tried"], "The try of the friend is lost", 60)
    finally:
        session("stop")
        connection.close()
        for moment in made:
            api("/api/moments/delete", {"id": moment})
        api("/api/settings", {"replay": False})
        os.unlink(path)


chosen = sys.argv[2:]
unknown = [name for name in chosen if f"test_{name}" not in globals()]
if unknown:
    sys.exit(f"No such test: {', '.join(unknown)}")
failed = 0
for name, test in list(globals().items()):
    if name.startswith("test_") and (not chosen or name[5:] in chosen):
        begin = time.monotonic()
        try:
            test()
            print(f"ok    {name[5:]} ({time.monotonic() - begin:.0f} s)", flush=True)
        except Exception as e:
            failed += 1
            print(f"FAIL  {name[5:]}: {type(e).__name__}: {e}", flush=True)
            if token:
                session("stop")
                time.sleep(12)
sys.exit(1 if failed else 0)
