"""Explain the state of the container in one page, without any secret in it."""

import os
import re
import shutil
import subprocess

from . import config, gpu, ipc, tls

PROBE_TIMEOUT = 20


def _run(cmd, env=None):
    base = {**os.environ, "DISPLAY": config.DISPLAY, "XAUTHORITY": config.XAUTHORITY}
    if env is not None:
        base.update(env)
    return gpu._run(gpu.as_gamer(cmd), PROBE_TIMEOUT, base)


def _find(text, *labels):
    for line in text.splitlines():
        for label in labels:
            if label in line:
                return line.split(":" if ":" in line else "=", 1)[-1].strip()
    return None


def main():
    problems = []

    def line(name, value, problem=None):
        print(f"{'!!' if problem else 'ok'}  {name:<16} {value}")
        if problem:
            problems.append(problem)

    print(f"Couchlane {config.version()}\n")
    report, backend = gpu.load_report(), gpu.active_display()
    if not report:
        print("The container is not set up yet. Look at its log for errors.")
        return 1
    chosen = report.get("gpu")
    others = [g for g in report["available"] if g != chosen]
    line("GPU", " ".join(str(chosen.get(k)) for k in ("vendor", "name", "pci", "driver") if chosen.get(k))
         if chosen else "none", None if chosen else
         "No GPU is available. NVIDIA: install the NVIDIA Container Toolkit. AMD or Intel: pass /dev/dri.")
    for other in others:
        line("other GPU", f"{other['vendor']} {other['pci']} (set COUCHLANE_GPU={other['pci']} to use it)")
    line("encoder", f"{report['encoder']} ({report['encoder_note']})",
         f"Video is encoded by the CPU: {report['encoder_note']}." if chosen and report["encoder"] == "x264" else None)
    line("display", backend or "not running", None if backend else
         "The X server is not running. See /var/log/supervisor/xorg.log.")
    if backend:
        env = gpu.session_env(report, backend)
        accelerated = gpu.is_hardware_display(report, backend)
        _, text = _run(["glxinfo", "-B"], env)
        renderer = _find(text, "OpenGL renderer string")
        software = not renderer or any(n in renderer.lower() for n in ("llvmpipe", "softpipe"))
        line("OpenGL", renderer or "not working",
             "Games using OpenGL are rendered by the CPU." if chosen and software else None)
        _, text = _run(["vulkaninfo", "--summary"], env)
        device = _find(text, "deviceName")
        line("Vulkan", device or "not working",
             "No Vulkan driver works, so Proton games will not start." if not device else
             "Games using Vulkan are rendered by the CPU." if chosen and "llvmpipe" in device else None)
        line("Chromium flags", " ".join(gpu.chrome_flags(report, backend)),
             None if accelerated or not chosen else "The hub is drawn by the CPU.")
    for name, path in (("controllers", "/dev/uinput"),):
        ok = os.path.exists(path) and _run(["test", "-w", path])[0] == 0
        line(name, path if ok else f"{path} is not writable", None if ok else
             "Controllers will not work. Pass /dev/uinput to the container and run 'modprobe uinput' on the host.")
    sandbox = _run(["unshare", "--user", "--map-root-user", "--mount", "mount", "-t", "tmpfs", "tmpfs", "/tmp"])[0] == 0
    line("sandbox", "available" if sandbox else "blocked", None if sandbox else
         "Windows games of Steam will not start. Use the security_opt lines of docker-compose.yml. On Ubuntu hosts, "
         "also run 'sysctl -w kernel.apparmor_restrict_unprivileged_userns=0'.")
    for name, path in (("games", config.GAMES_DIR), ("settings", config.HOME)):
        try:
            free = shutil.disk_usage(path).free / 1024 ** 3
            line(name, f"{free:.0f} GB free in {path}", f"{path} is almost full." if free < 5 else None)
        except OSError as e:
            line(name, str(e), f"{path} is not available.")
    digest = tls.fingerprint()
    line("certificate", ":".join(re.findall("..", digest.upper())) if digest else "not readable",
         None if digest else f"{config.TLS_CERT} is missing or is not readable.")
    session = ipc.status()
    line("session", f"{session['state']} {session.get('app') or ''}".strip(),
         "The session manager is not running. See /var/log/supervisor/session.log."
         if session["state"] == "unavailable" else None)
    if os.geteuid() == 0:
        res = subprocess.run(["supervisorctl", "-c", "/etc/supervisor/conf.d/supervisord.conf", "status"],
                             capture_output=True, text=True)
        for entry in res.stdout.splitlines():
            name, state = (entry.split() + ["", ""])[:2]
            line(name, state, None if state == "RUNNING" else f"The service '{name}' is {state.lower()}.")
    print("\nNo problem found." if not problems else "\nProblems:")
    for problem in problems:
        print(f"  - {problem}")
    return 1 if problems else 0
