"""GPU detection and everything derived from it.

One place decides which GPU is used, which encoder works, which X server to
start and which environment games need. The result is a plain dictionary saved
in ``config.GPU_FILE`` so every process (and ``couchlane doctor``) agrees.
"""

import ctypes
import glob
import os
import re
import subprocess

from . import config

VENDORS = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
ICD_DIRS = ("/etc/vulkan/icd.d", "/usr/share/vulkan/icd.d")
ICD_NAMES = {
    "nvidia": ("nvidia_icd",),
    "amd": ("radeon_icd",),
    "intel": ("intel_icd", "intel_hasvk_icd"),
    "nouveau": ("nouveau_icd",),
    "software": ("lvp_icd",),
}
ENCODERS = ("nvenc", "vaapi", "x264")
GRAB_BACKENDS = ("xcb", "drm", "nvfbc")
DISPLAY_BACKENDS = ("nvidia", "nvidia-headless", "modesetting", "xvnc", "dummy")
NVIDIA_XORG_DRIVER = "/usr/lib/xorg/modules/drivers/nvidia_drv.so"
NVIDIA_XORG_GLX = "/usr/lib/xorg/modules/extensions/libglxserver_nvidia.so"


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _run(cmd, timeout=15, env=None):
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            env={**os.environ, **(env or {})},
        )
        return res.returncode, res.stdout + res.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def as_gamer(cmd):
    """Run probes with the permissions games will really have."""
    return ["runuser", "-u", config.GAMER, "--"] + cmd if os.geteuid() == 0 else cmd


def list_drm_gpus(sys_root="/sys", dev_root="/dev"):
    """GPUs whose render node is present in this container."""
    gpus = []
    for node in sorted(glob.glob(f"{sys_root}/class/drm/renderD*")):
        name = os.path.basename(node)
        dev = os.path.join(dev_root, "dri", name)
        if not os.path.exists(dev):
            continue
        device = os.path.realpath(os.path.join(node, "device"))
        vendor_id = _read(os.path.join(device, "vendor"))
        driver = os.path.basename(os.path.realpath(os.path.join(device, "driver")))
        vendor = VENDORS.get(vendor_id, "other")
        if vendor == "nvidia" and driver == "nouveau":
            vendor = "nouveau"
        cards = sorted(
            os.path.basename(c) for c in glob.glob(os.path.join(device, "drm/card*"))
            if re.fullmatch(r"card\d+", os.path.basename(c))
        )
        card = cards[0] if cards else None
        connected = any(
            _read(os.path.join(c, "status")) == "connected"
            for c in glob.glob(os.path.join(device, f"drm/{card}/{card}-*"))
        ) if card else False
        vram = _read(os.path.join(device, "mem_info_vram_total"))
        gpus.append({
            "vendor": vendor,
            "vendor_id": vendor_id,
            "device_id": _read(os.path.join(device, "device")),
            "pci": os.path.basename(device),
            "driver": driver,
            "render_node": dev,
            "card_node": os.path.join(dev_root, "dri", card) if card else None,
            "connected": connected,
            "vram_bytes": int(vram) if vram.isdigit() else 0,
        })
    return gpus


def list_nvidia_gpus():
    """NVIDIA GPUs reachable through the proprietary driver in this container."""
    if not os.path.exists("/dev/nvidiactl"):
        return []
    code, out = _run([
        "nvidia-smi",
        "--query-gpu=index,name,pci.bus_id,driver_version,encoder.stats.sessionCount",
        "--format=csv,noheader",
    ])
    gpus = []
    if code == 0:
        for line in out.splitlines():
            fields = [f.strip() for f in line.split(",")]
            if len(fields) != 5:
                continue
            gpus.append({
                "vendor": "nvidia",
                "index": fields[0],
                "name": fields[1],
                "pci": normalize_pci(fields[2]),
                "driver": fields[3],
                # GPUs without NVENC report "[N/A]" or "[Not Supported]".
                "has_encoder": fields[4].isdigit(),
            })
    return gpus


def normalize_pci(value):
    """nvidia-smi prints 00000000:01:00.0, sysfs prints 0000:01:00.0."""
    m = re.fullmatch(r"([0-9a-fA-F]+):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-9a-fA-F])", value)
    if not m:
        return value.lower()
    return f"{int(m[1], 16):04x}:{m[2]}:{m[3]}.{m[4]}".lower()


def xorg_bus_id(pci):
    """Xorg wants decimal numbers: PCI:bus@domain:device:function."""
    m = re.fullmatch(r"([0-9a-f]+):([0-9a-f]{2}):([0-9a-f]{2})\.([0-9a-f])", pci or "")
    if not m:
        return None
    domain, bus, dev, func = (int(x, 16) for x in m.groups())
    return f"PCI:{bus}@{domain}:{dev}:{func}"


def choose_gpu(nvidia, drm, wanted="auto"):
    """Pick a GPU. ``wanted`` is auto, a vendor, a PCI address, a render node or software."""
    wanted = (wanted or "auto").strip().lower()
    if wanted == "software":
        return None
    nvidia_pci = {g["pci"] for g in nvidia}
    mesa = [g for g in drm if g["pci"] not in nvidia_pci and g["vendor"] != "nvidia"]
    # The largest dedicated VRAM first, so a discrete Radeon wins over an APU.
    rank = {"amd": 0, "intel": 1, "nouveau": 2, "other": 3}
    mesa.sort(key=lambda g: (rank[g["vendor"]], -g["vram_bytes"], g["render_node"]))
    candidates = list(nvidia) + mesa
    if wanted != "auto":
        matching = [
            g for g in candidates
            if wanted in (g["vendor"], g["pci"], g.get("render_node"))
        ]
        if matching:
            return matching[0]
        print(f"[gpu] COUCHLANE_GPU={wanted} does not match any available GPU, using auto.")
    return candidates[0] if candidates else None


def find_icds(kind, dirs=ICD_DIRS):
    """Vulkan manifests that exist. Names differ between Mesa builds:
    radeon_icd.json, radeon_icd.x86_64.json and radeon_icd.i686.json."""
    found = []
    for directory in dirs:
        for name in ICD_NAMES.get(kind, ()):
            found += sorted(
                p for p in glob.glob(os.path.join(directory, name + "*.json"))
                if re.fullmatch(re.escape(name) + r"(\.\w+)?\.json", os.path.basename(p))
            )
    return found


def parse_vainfo(output):
    """Return "full", "lp" (Intel low-power only) or None for H.264 encoding."""
    # Kyber encodes with the High profile, so Constrained Baseline alone is not enough.
    entries = re.findall(r"VAProfileH264High\s*:\s*(VAEntrypointEncSlice(?:LP)?)\s*$", output, re.M)
    if "VAEntrypointEncSlice" in entries:
        return "full"
    if "VAEntrypointEncSliceLP" in entries:
        return "lp"
    return None


def probe_vaapi(gpu):
    """Find a VA-API driver able to encode H.264. Returns (driver, mode, log)."""
    drivers = {"intel": ("iHD", "i965"), "amd": ("radeonsi",)}.get(gpu["vendor"], (None,))
    log = ""
    low_power = None
    for driver in drivers:
        env = {"LIBVA_DRIVER_NAME": driver} if driver else {}
        _, out = _run(
            as_gamer(["vainfo", "--display", "drm", "--device", gpu["render_node"]]), env=env)
        log += out
        mode = parse_vainfo(out)
        if mode == "full":
            return driver, mode, log
        if mode == "lp" and low_power is None:
            low_power = driver
    return (low_power, "lp", log) if low_power else (None, None, log)


def has_library(name):
    try:
        ctypes.CDLL(name)
        return True
    except OSError:
        return False


def choose_encoder(gpu, override=None):
    """Return (encoder, extra environment, note)."""
    override = (override or "auto").strip().lower()
    if override != "auto" and override not in ENCODERS:
        print(f"[gpu] COUCHLANE_ENCODER={override} is not one of {', '.join(ENCODERS)}, using auto.")
        override = "auto"
    if override == "x264" or gpu is None:
        return "x264", {}, "software encoding on the CPU"
    if gpu["vendor"] == "nvidia":
        if override in ("auto", "nvenc"):
            if gpu.get("has_encoder") and has_library("libnvidia-encode.so.1"):
                return "nvenc", {}, "NVENC"
            reason = (
                "this GPU has no NVENC encoder" if not gpu.get("has_encoder")
                else "libnvidia-encode is missing (add 'video' to NVIDIA_DRIVER_CAPABILITIES)"
            )
            if override == "nvenc":
                print(f"[gpu] NVENC was requested, but {reason}.")
            return "x264", {}, f"software encoding: {reason}"
        return "x264", {}, "software encoding: VA-API is not available with the NVIDIA driver"
    driver, mode, log = probe_vaapi(gpu)
    if mode:
        env = {"LIBVA_DRIVER_NAME": driver} if driver else {}
        if mode == "lp":
            env["KYBER_VAAPI_LOW_POWER"] = "1"
        return "vaapi", env, f"VA-API {driver or ''}{' (low power)' if mode == 'lp' else ''}".strip()
    last = (log.strip().splitlines() or ["no output"])[-1]
    return "x264", {}, f"software encoding: no VA-API H.264 encoder on {gpu['render_node']} ({last})"


def nvidia_xorg_ready():
    return os.path.exists(NVIDIA_XORG_DRIVER) and os.path.exists(NVIDIA_XORG_GLX)


def display_candidates(gpu, wanted="auto", nvidia_ready=None):
    """X servers to try, best first. The next one is used when one fails to start."""
    wanted = (wanted or "auto").strip().lower()
    if nvidia_ready is None:
        nvidia_ready = nvidia_xorg_ready()
    vendor = gpu["vendor"] if gpu else None
    if vendor == "nvidia":
        # The first one fails while the host itself shows something on this GPU.
        auto = ["nvidia", "nvidia-headless"] if nvidia_ready else []
    elif gpu:
        # A real Xorg needs a connected monitor. Xvnc renders on the GPU without one,
        # supports any resolution and does not fight with a desktop on the host.
        auto = ["modesetting", "xvnc"] if gpu.get("connected") and gpu.get("card_node") else ["xvnc"]
    else:
        auto = []
    if wanted in DISPLAY_BACKENDS:
        order = [wanted] + [b for b in auto if b != wanted]
    else:
        if wanted == "xorg":
            auto = [b for b in auto if b != "xvnc"]
            if gpu and vendor != "nvidia" and "modesetting" not in auto:
                auto.insert(0, "modesetting")
        elif wanted != "auto":
            print(f"[gpu] COUCHLANE_DISPLAY_BACKEND={wanted} is unknown, using auto.")
        order = auto
    return order + ([] if "dummy" in order else ["dummy"])


def detect():
    nvidia = list_nvidia_gpus()
    drm = list_drm_gpus()
    gpu = choose_gpu(nvidia, drm, os.environ.get("COUCHLANE_GPU", "auto"))
    encoder, encoder_env, note = choose_encoder(gpu, os.environ.get("COUCHLANE_ENCODER"))
    grab = os.environ.get("COUCHLANE_GRAB_BACKEND", "xcb").strip().lower()
    if grab not in GRAB_BACKENDS:
        print(f"[gpu] COUCHLANE_GRAB_BACKEND={grab} is unknown, using xcb.")
        grab = "xcb"
    return {
        "gpu": gpu,
        # The proprietary driver also has a render node for the same GPU.
        "available": nvidia + [g for g in drm if g["pci"] not in {n["pci"] for n in nvidia}],
        "encoder": encoder,
        "encoder_env": encoder_env,
        "encoder_note": note,
        "grab_backend": grab,
        "display_candidates": display_candidates(gpu, os.environ.get("COUCHLANE_DISPLAY_BACKEND")),
    }


def load_report():
    return config.read_json(config.GPU_FILE, {}) or {}


def active_display():
    return (config.read_json(config.DISPLAY_FILE, {}) or {}).get("backend")


def is_hardware_display(report, backend):
    """True when OpenGL on this X server is rendered by the GPU."""
    nvidia = ("nvidia", "nvidia-headless")
    return bool(report.get("gpu")) and backend in (*nvidia, "modesetting", "xvnc") and (
        backend in nvidia) == (report["gpu"]["vendor"] == "nvidia")


def session_env(report, backend, icd_dirs=ICD_DIRS):
    """Environment for games and launchers.

    A variable that points at a missing driver disables acceleration entirely,
    so nothing is set unless the matching files exist."""
    gpu = report.get("gpu")
    env = dict(report.get("encoder_env") or {})
    env.pop("KYBER_VAAPI_LOW_POWER", None)
    if not is_hardware_display(report, backend):
        # The X server cannot display GPU buffers, let Mesa render with llvmpipe.
        # Vulkan can still use the GPU, so it is left alone when there is one.
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
        if not gpu:
            icds = find_icds("software", icd_dirs)
            if icds:
                env["VK_DRIVER_FILES"] = ":".join(icds)
        elif gpu["vendor"] == "nvidia":
            env["__GLX_VENDOR_LIBRARY_NAME"] = "mesa"
        return env
    icds = find_icds(gpu["vendor"], icd_dirs)
    if icds:
        env["VK_DRIVER_FILES"] = ":".join(icds)
    if gpu["vendor"] == "nvidia":
        env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"
    else:
        if len([g for g in report.get("available", []) if g.get("render_node")]) > 1:
            env["DRI_PRIME"] = "pci-" + re.sub(r"[:.]", "_", gpu["pci"])
            env["MESA_VK_DEVICE_SELECT"] = "{}:{}".format(
                gpu["vendor_id"].removeprefix("0x"), gpu["device_id"].removeprefix("0x"))
    return env


def chrome_flags(report, backend):
    """Flags for Chromium-based interfaces."""
    if not is_hardware_display(report, backend):
        # Plain software compositing is faster than emulating a GPU with SwiftShader.
        return ["--disable-gpu"]
    flags = [
        "--ignore-gpu-blocklist",
        "--use-gl=angle",
        "--use-angle=gl",
        "--enable-gpu-rasterization",
    ]
    if report["gpu"]["vendor"] in ("amd", "intel"):
        flags.append("--enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL")
    return flags
