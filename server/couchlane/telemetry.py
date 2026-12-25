"""Hardware usage and system information."""

import glob
import os
import re
import socket
import subprocess
import threading
import time

from . import config, display, gpu

CACHE_SECONDS = 1.5
_lock = threading.Lock()
_cache = {"time": 0.0, "data": None}
_cpu = {"total": 0, "idle": 0}
_name = {}


def _number(text):
    try:
        return round(float(text))
    except (TypeError, ValueError):
        return None


def _nvidia(chosen):
    empty = dict.fromkeys(("gpu_load", "gpu_temp", "vram_used", "vram_total", "power_draw", "fan_speed"))
    try:
        res = subprocess.run(
            ["nvidia-smi", "-i", str(chosen.get("index", "0")),
             "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw,fan.speed",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return empty
    if res.returncode != 0 or not res.stdout.strip():
        return empty
    return dict(zip(empty, (_number(f) for f in res.stdout.splitlines()[0].split(","))))


def _sysfs(chosen, sys_root="/sys"):
    device = os.path.join(sys_root, "bus/pci/devices", chosen.get("pci", ""))

    def read(pattern, scale=1):
        for path in sorted(glob.glob(os.path.join(device, pattern))):
            value = _number(gpu._read(path))
            if value is not None:
                return round(value / scale)
        return None

    fan, fan_max = read("hwmon/hwmon*/pwm1"), read("hwmon/hwmon*/pwm1_max") or 255
    power = read("hwmon/hwmon*/power1_average", 1e6)
    return {
        "gpu_load": read("gpu_busy_percent"),
        "gpu_temp": read("hwmon/hwmon*/temp1_input", 1000),
        "vram_used": read("mem_info_vram_used", 1024 ** 2),
        "vram_total": read("mem_info_vram_total", 1024 ** 2),
        "power_draw": power if power is not None else read("hwmon/hwmon*/power1_input", 1e6),
        "fan_speed": round(100 * fan / fan_max) if fan is not None else None,
    }


def _gpu_usage():
    chosen = gpu.load_report().get("gpu")
    if not chosen:
        return dict.fromkeys(("gpu_load", "gpu_temp", "vram_used", "vram_total", "power_draw", "fan_speed"))
    return _nvidia(chosen) if chosen["vendor"] == "nvidia" else _sysfs(chosen)


def _cpu_load():
    try:
        with open("/proc/stat", encoding="ascii") as f:
            values = [int(v) for v in f.readline().split()[1:9]]
    except (OSError, ValueError):
        return None
    total, idle = sum(values), values[3] + values[4]
    spent, rest = total - _cpu["total"], idle - _cpu["idle"]
    first = _cpu["total"] == 0
    _cpu.update(total=total, idle=idle)
    return None if first or spent <= 0 else max(0, min(100, round(100 * (spent - rest) / spent)))


def _memory():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            info = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in f)}
        return (info["MemTotal"] - info["MemAvailable"]) // 1024, info["MemTotal"] // 1024
    except (OSError, ValueError, KeyError, IndexError):
        return None, None


def read(session=None):
    with _lock:
        now = time.time()
        if not _cache["data"] or now - _cache["time"] > CACHE_SECONDS:
            used, total = _memory()
            _cache.update(time=now, data={
                "gpu": _gpu_usage(), "cpu_load": _cpu_load(),
                "ram_used_mb": used, "ram_total_mb": total, "timestamp": now})
        data = dict(_cache["data"])
    data["active_app"] = (session or {}).get("app") or "menu"
    return data


def gpu_name(chosen):
    if not chosen:
        return "CPU rendering"
    if chosen.get("name"):
        return re.sub(r"^NVIDIA\s+(GeForce\s+)?", "", chosen["name"])
    if chosen["pci"] not in _name:
        label = chosen["vendor"].upper()
        try:
            res = subprocess.run(["lspci", "-s", chosen["pci"]], capture_output=True, text=True, timeout=3)
            text = res.stdout.strip().split(": ", 1)[-1]
            brackets = re.findall(r"\[([^\]]+)\]", text)
            names = [b for b in brackets if b not in ("AMD/ATI",)]
            label = (names[-1] if names else re.sub(r"\s*\(rev.*", "", text))[:60] or label
        except (OSError, subprocess.TimeoutExpired):
            pass
        _name[chosen["pci"]] = label
    return _name[chosen["pci"]]


def network_card(root="/"):
    """Hardware address of the card on the local network, which can wake the machine up."""
    try:
        with open(os.path.join(root, "proc/net/route"), encoding="ascii") as f:
            routes = [line.split() for line in f.readlines()[1:]]
        name = next(route[0] for route in routes if route[1] == "00000000")
        with open(os.path.join(root, "sys/class/net", name, "address"), encoding="ascii") as f:
            address = f.read().strip()
    except (OSError, StopIteration, IndexError):
        return None
    return address if re.fullmatch(r"(?!00:00:00:00:00:00)[0-9a-f]{2}(:[0-9a-f]{2}){5}", address) else None


def system_info():
    report = gpu.load_report()
    mode = display.current_mode()
    backend = gpu.active_display()
    return {
        "version": config.version(),
        "hostname": os.environ.get("SERVER_NAME") or socket.gethostname(),
        "gpu": gpu_name(report.get("gpu")),
        "accelerated": gpu.is_hardware_display(report, backend),
        "display": backend,
        "encoder": report.get("encoder"),
        "resolution": f"{mode['width']}x{mode['height']} {mode['rate']}Hz" if mode else None,
        "mode": mode,
        "network_card": network_card(),
    }
