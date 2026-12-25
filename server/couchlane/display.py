"""Change the resolution of the virtual display."""

import os
import re
import subprocess
import threading

from . import config

MIN_WIDTH, MAX_WIDTH = 640, 7680
MIN_HEIGHT, MAX_HEIGHT = 480, 4320
MIN_RATE, MAX_RATE = 30, 240
_lock = threading.Lock()


def run(*cmd):
    """Return the output of a command, or None when it fails."""
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=10,
            env={**os.environ, "DISPLAY": config.DISPLAY})
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"[display] {cmd[0]}: {e}")
        return None
    if res.returncode != 0:
        print(f"[display] '{' '.join(cmd)}' failed: {res.stderr.strip()}")
        return None
    return res.stdout


def normalize(width, height, rate):
    """Clamp to what encoders accept. Dimensions must be even."""
    width = max(MIN_WIDTH, min(int(width), MAX_WIDTH)) // 2 * 2
    height = max(MIN_HEIGHT, min(int(height), MAX_HEIGHT)) // 2 * 2
    return width, height, max(MIN_RATE, min(int(rate), MAX_RATE))


def parse_xrandr(text):
    """Return (outputs, active output) where outputs maps names to {mode: [(rate, current)]}."""
    outputs, primary, active, current = {}, None, None, None
    for line in text.splitlines():
        head = re.match(r"(\S+) (connected|disconnected)(.*)$", line)
        if head:
            current = head[1] if head[2] == "connected" else None
            if current:
                outputs[current] = {}
                if head[3].startswith(" primary"):
                    primary = current
                if not active and re.search(r"\b\d+x\d+\+\d+\+\d+", head[3]):
                    active = current
            continue
        mode = re.match(r"\s+(\S+)\s+(.*)$", line)
        if current and mode:
            rates = [(float(r), "*" in flags)
                     for r, flags in re.findall(r"(\d+(?:\.\d+)?)([*+ ]*)", mode[2])]
            if rates:
                outputs[current][mode[1]] = rates
    return outputs, primary or active or next(iter(outputs), None)


def _virtual_mode(text):
    """The mode of a screen without any output. The capture reads the same property."""
    size = re.search(r"^Screen 0:.*\bcurrent (\d+) x (\d+)", text, re.M)
    if not size:
        return None
    rate = re.search(r"= (\d+)", run("xprop", "-root", "_KYBER_RATE") or "")
    return {"output": "virtual", "width": int(size[1]), "height": int(size[2]),
            "rate": int(rate[1]) if rate else 0}


def _resize_virtual(previous, width, height, rate):
    if run("xrandr", "--fb", f"{width}x{height}") is None:
        return {"status": "error", "error": f"The display does not support {width}x{height}", "current": previous}
    run("xprop", "-root", "-f", "_KYBER_RATE", "32c", "-set", "_KYBER_RATE", str(rate))
    # The capture needs a monitor and recognizes it by its name, which cannot be replaced directly.
    if "kyber " in (run("xrandr", "--listmonitors") or ""):
        run("xrandr", "--delmonitor", "kyber")
    run("xrandr", "--setmonitor", "kyber",
        f"{width}/{width * 254 // 960}x{height}/{height * 254 // 960}+0+0", "none")
    return {"status": "ok", **current_mode()}


def current_mode():
    text = run("xrandr", "--current") or ""
    outputs, output = parse_xrandr(text)
    if not output:
        return _virtual_mode(text)
    for name, rates in outputs.get(output, {}).items():
        for rate, is_current in rates:
            size = re.match(r"(\d+)x(\d+)", name)
            if is_current and size:
                return {"output": output, "width": int(size[1]), "height": int(size[2]), "rate": round(rate)}
    return None


def modeline(width, height, rate):
    """Return (name, timings) of a mode for a virtual output."""
    # Fixed blanking intervals: nothing scans this output, so any valid timing works.
    h_sync_start, h_sync_end, h_total = width + 88, width + 132, width + 280
    v_sync_start, v_sync_end, v_total = height + 4, height + 9, height + 45
    # The clock includes blanking pixels and lines. The name is distinct so that a
    # reconnecting client cannot pick an old mode with the wrong refresh rate.
    clock = round(h_total * v_total * rate / 1_000_000, 3)
    return f"{width}x{height}_{rate}.00_kyber", [
        str(clock), str(width), str(h_sync_start), str(h_sync_end), str(h_total),
        str(height), str(v_sync_start), str(v_sync_end), str(v_total), "-hsync", "+vsync"]


def _is_active(width, height):
    mode = current_mode()
    return mode if mode and (mode["width"], mode["height"]) == (width, height) else None


def set_resolution(width, height, rate=60):
    width, height, rate = normalize(width, height, rate)
    with _lock:
        outputs, output = parse_xrandr(run("xrandr", "--current") or "")
        previous = current_mode()
        if not output and not previous:
            return {"status": "error", "error": "The display is not available"}
        if previous and (previous["width"], previous["height"], previous["rate"]) == (width, height, rate):
            return {"status": "ok", **previous}
        if not output:
            return _resize_virtual(previous, width, height, rate)
        modes = outputs[output]
        plain, (custom, timings) = f"{width}x{height}", modeline(width, height, rate)

        def has_rate(name):
            return any(abs(r - rate) < 1 for r, _ in modes.get(name, []))

        attempts = []
        if has_rate(plain):
            attempts.append((plain, True))
        attempts.append((custom, False))
        if plain in modes and not has_rate(plain):
            attempts.append((plain, False))
        for name, with_rate in attempts:
            if name == custom and custom not in modes:
                # newmode fails when an earlier attempt already created it.
                run("xrandr", "--newmode", custom, *timings)
                if run("xrandr", "--addmode", output, custom) is None:
                    continue
            cmd = ["xrandr", "--output", output, "--mode", name]
            if with_rate:
                cmd += ["--rate", str(rate)]
            if run(*cmd) is not None:
                active = _is_active(width, height)
                if active:
                    return {"status": "ok", **active}
        # Virtual servers such as Xvnc accept a plain size change.
        if run("xrandr", "--size", plain) is not None:
            active = _is_active(width, height)
            if active:
                return {"status": "ok", **active}
        if not current_mode():
            run("xrandr", "--output", output, "--auto")
        return {"status": "error", "error": f"The display does not support {width}x{height} at {rate} Hz",
                "current": current_mode()}
