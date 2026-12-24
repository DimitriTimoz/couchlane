"""Start the X server, falling back to the next backend when one does not work."""

import os
import re
import signal
import subprocess
import sys
import time

from . import config, display, gpu, inputs

START_TIMEOUT = 20
XORG_CONF = "/etc/X11/kyber.conf"


def initial_mode():
    m = re.fullmatch(r"\s*(\d{3,5})x(\d{3,5})\s*", os.environ.get("RESOLUTION", ""))
    width, height = (int(m[1]), int(m[2])) if m else (1920, 1080)
    rate = os.environ.get("REFRESH_RATE", "60").strip()
    return display.normalize(width, height, int(rate) if rate.isdigit() else 60)


def write_xorg_conf(backend, chosen):
    with open(os.path.join(config.ETC_DIR, f"xorg.{backend}.conf"), encoding="utf-8") as f:
        text = f.read()
    device = ""
    if backend in ("nvidia", "nvidia-headless"):
        # Xorg needs an explicit address as soon as the host has a second GPU.
        bus = gpu.xorg_bus_id((chosen or {}).get("pci"))
        device = f'    BusID          "{bus}"\n' if bus else ""
    if backend == "nvidia":
        subprocess.run([sys.executable, "/usr/local/bin/make_edid.py", "/etc/X11/edid.bin"], check=True)
    elif backend == "modesetting" and chosen and chosen.get("card_node"):
        device = f'    Option         "kmsdev" "{chosen["card_node"]}"\n'
    text = text.replace("    # @DEVICE@\n", device)
    config.write_atomic(XORG_CONF, text)


def command(backend, chosen):
    number = config.DISPLAY
    width, height, rate = initial_mode()
    if backend == "xvnc":
        # Xvnc insists on a VNC listener. Use a private socket nobody connects to.
        cmd = [
            "/usr/bin/Xtigervnc", number, "-geometry", f"{width}x{height}", "-depth", "24",
            "-FrameRate", str(rate), "-rfbport", "-1",
            "-rfbunixpath", os.path.join(config.RUN_DIR, "xvnc.sock"), "-rfbunixmode", "0600",
            "-SecurityTypes", "None", "-nolisten", "tcp", "-noreset", "-auth", config.XAUTHORITY,
        ]
        if chosen and chosen.get("render_node"):
            cmd += ["-rendernode", chosen["render_node"]]
        return ["setpriv", "--reuid", config.GAMER, "--regid", config.GAMER, "--init-groups",
                "env", f"HOME={config.HOME}", f"USER={config.GAMER}", *cmd]
    write_xorg_conf(backend, chosen)
    # -novtswitch and -sharevts keep this server away from the consoles of the host.
    return [
        "/usr/lib/xorg/Xorg", number, "-config", XORG_CONF, "-auth", config.XAUTHORITY,
        "-nolisten", "tcp", "-noreset", "-novtswitch", "-sharevts",
        "+extension", "GLX", "+extension", "RANDR", "+extension", "RENDER",
        "-logfile", f"/var/log/Xorg.{number.lstrip(':')}.log",
    ]


def clean_stale():
    number = config.DISPLAY.lstrip(":").split(".")[0]
    for path in (f"/tmp/.X{number}-lock", f"/tmp/.X11-unix/X{number}",
                 os.path.join(config.RUN_DIR, "xvnc.sock"), config.DISPLAY_FILE):
        if os.path.lexists(path):
            os.unlink(path)
    os.makedirs("/tmp/.X11-unix", exist_ok=True)
    os.chmod("/tmp/.X11-unix", 0o1777)


def is_ready():
    return subprocess.run(["xdpyinfo"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env={**os.environ, "DISPLAY": config.DISPLAY,
                               "XAUTHORITY": config.XAUTHORITY}).returncode == 0


def start(backend, chosen):
    clean_stale()
    print(f"[display] Starting {backend}...")
    try:
        proc = subprocess.Popen(command(backend, chosen))
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"[display] {backend} cannot start: {e}")
        return None
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            print(f"[display] {backend} exited with code {proc.returncode}.")
            return None
        if is_ready():
            return proc
        time.sleep(0.2)
    print(f"[display] {backend} did not answer within {START_TIMEOUT} seconds.")
    proc.kill()
    proc.wait()
    return None


def main():
    report = gpu.load_report()
    candidates = report.get("display_candidates") or ["dummy"]
    proc = None

    def stop(signum, _frame):
        if proc and proc.poll() is None:
            proc.terminate()
        else:
            sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    for backend in candidates:
        proc = start(backend, report.get("gpu"))
        if proc:
            break
    if not proc:
        print("[display] No X server could be started. Run 'kyber-gaming doctor' for details.")
        sys.exit(1)
    if backend == "nvidia-headless":
        display.set_resolution(*initial_mode())
    info = {"backend": backend, "accelerated": gpu.is_hardware_display(report, backend)}
    owner = os.stat(config.RUN_DIR)
    config.write_json(config.DISPLAY_FILE, info, 0o644, (owner.st_uid, owner.st_gid))
    print(f"[display] {backend} is ready ({'GPU' if info['accelerated'] else 'CPU'} rendering).")
    inputs.start()
    if report.get("gpu") and not info["accelerated"]:
        print("[display] WARNING: a GPU was found, but the display cannot use it. "
              "Run 'kyber-gaming doctor' for details.")
    sys.exit(proc.wait())
