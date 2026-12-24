#!/usr/bin/python3
"""Test of a running container. Runs inside it, as the gamer user. See run.sh."""

import base64
import hashlib
import hmac
import json
import os
import signal
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/kyber/server")
from kyber_gaming import config  # noqa: E402
from kyber_gaming.windows import HUB_CLASS, Desktop  # noqa: E402

CONTROL = f"https://127.0.0.1:{config.CONTROL_PORT}"
STREAM = f"https://127.0.0.1:{config.STREAM_PORT}"
TLS = ssl._create_unverified_context()
desktop = Desktop(config.DISPLAY)
token = None


def request(url, body=None, method=None, authorization=None):
    data = json.dumps(body).encode() if body is not None else None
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


def test_hub_is_shown():
    until(lambda: in_front(HUB_CLASS), "The hub is not in front", 90)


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


failed = 0
for name, test in list(globals().items()):
    if name.startswith("test_"):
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
