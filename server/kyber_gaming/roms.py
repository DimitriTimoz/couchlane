"""Console games in ``/games/roms``, listed next to the games of the stores.

A folder is one console. A game is shown when something can run it: Eglantine, or a libretro
core that comes with the image or that the user downloaded in RetroArch.
"""

import hashlib
import os
import re

from . import config

SYSTEM_CORES = "/usr/lib/x86_64-linux-gnu/libretro"
MAX_FILES = 20000
MAX_DEPTH = 4
PICTURES = (".png", ".jpg", ".jpeg", ".webp")

# Console: folders, extensions, cores from the preferred one.
CONSOLES = {
    "switch": (("eglantine/games", "switch"), ("nsp", "xci", "nsz", "xcz", "nup", "nro"), ()),
    "nes": (("nes", "famicom"), ("nes", "fds", "unf"), ("mesen", "fceumm", "nestopia")),
    "snes": (("snes", "sfc"), ("sfc", "smc"), ("snes9x", "bsnes")),
    "n64": (("n64",), ("z64", "n64", "v64"), ("mupen64plus_next", "parallel_n64")),
    "gb": (("gb", "gbc"), ("gb", "gbc"), ("gambatte", "mgba", "sameboy")),
    "gba": (("gba",), ("gba",), ("mgba", "vbam")),
    "nds": (("nds", "ds"), ("nds",), ("melondsds", "melonds", "desmume")),
    "megadrive": (("megadrive", "genesis"), ("md", "gen", "smd", "bin"), ("genesis_plus_gx", "picodrive")),
    "mastersystem": (("mastersystem", "gamegear"), ("sms", "gg"), ("genesis_plus_gx", "picodrive")),
    "pcengine": (("pcengine",), ("pce",), ("mednafen_pce_fast", "mednafen_pce")),
    "ps1": (("ps1", "psx"), ("m3u", "cue", "chd", "pbp"), ("swanstation", "mednafen_psx_hw", "mednafen_psx", "pcsx_rearmed")),
    "ps2": (("ps2",), ("iso", "chd", "cso"), ("pcsx2", "play")),
    "psp": (("psp",), ("iso", "cso", "pbp"), ("ppsspp",)),
    "dreamcast": (("dreamcast",), ("gdi", "chd", "cdi"), ("flycast",)),
    "gamecube": (("gamecube", "wii"), ("iso", "rvz", "gcz", "wbfs"), ("dolphin",)),
    "arcade": (("arcade",), ("zip", "7z"), ("fbneo", "mame", "mame2003_plus")),
}


def title(filename):
    """``Some_Game (Europe) [!] (Disc 2).cue`` is shown as ``Some Game, disc 2``."""
    stem = os.path.splitext(filename)[0]
    disc = re.search(r"[(\[](?:disc|disk|cd)\s*(\d+)", stem, re.I)
    name = re.sub(r"\s*(\[[^\]]*\]|\([^)]*\))\s*", " ", stem).replace("_", " ")
    name = re.sub(r"\s+", " ", name).strip(" -.") or stem
    # "Legend of Something, The" is how collections are often sorted.
    name = re.sub(r"^(.+), (The|A|An)\b(.*)$", r"\2 \1\3", name)
    return f"{name}, disc {disc[1]}" if disc else name


def core(names):
    for folder in (os.path.join(config.GAMES_DIR, "retroarch/cores"), SYSTEM_CORES):
        for name in names:
            path = os.path.join(folder, f"{name}_libretro.so")
            if os.path.isfile(path):
                return path
    return None


def _files(folder, watched):
    """Files of a folder and its subfolders, as (folder, names). Links are not followed."""
    left = MAX_FILES
    for path, folders, names in os.walk(folder):
        watched.add(path)
        if path[len(folder):].count(os.sep) >= MAX_DEPTH:
            folders.clear()
        folders[:] = [name for name in folders if not name.startswith(".")]
        left -= len(names)
        if left < 0:
            return
        yield path, names


def _cover(path, names):
    stem = os.path.splitext(os.path.basename(path))[0]
    for extension in PICTURES:
        if stem + extension in names:
            return os.path.join(os.path.dirname(path), stem + extension)
    return None


def _listed(folder, names):
    """Discs that a playlist of the same folder already contains."""
    found = set()
    for name in names:
        if name.lower().endswith(".m3u"):
            try:
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                    found.update(line.strip() for line in f.read(65536).splitlines())
            except OSError:
                pass
    return found


def scan(watched):
    """Yield (information, command, cover) of every game."""
    watched.add(os.path.join(config.GAMES_DIR, "retroarch/cores"))
    seen = set()
    for console, (folders, extensions, cores) in CONSOLES.items():
        for name in folders:
            root = os.path.join(config.ROMS_DIR, name)
            watched.add(root)
            real = os.path.realpath(root)
            if real in seen or not os.path.isdir(real):
                continue
            seen.add(real)
            runner = ["/usr/local/bin/eglantine", "-f", "-g"] if console == "switch" else None
            if not runner:
                library = core(cores)
                if not library:
                    continue
                runner = ["/usr/bin/retroarch", "--fullscreen", "-L", library]
            for folder, names in _files(real, watched):
                names = set(names)
                listed = _listed(folder, names)
                for filename in names:
                    if filename.startswith(".") or filename in listed:
                        continue
                    if os.path.splitext(filename)[1].lower().lstrip(".") not in extensions:
                        continue
                    path = os.path.join(folder, filename)
                    try:
                        size = os.stat(path).st_size
                    except OSError:
                        continue
                    if not size:
                        continue
                    key = hashlib.sha256(os.path.relpath(path, config.ROMS_DIR).encode("utf-8", "surrogateescape")).hexdigest()
                    cover = _cover(path, names)
                    yield {
                        "id": f"rom-{key[:20]}", "store": console, "name": title(filename), "size": size,
                        "last_played": 0, "seconds": 0, "installed": True, "progress": None,
                        "cover": bool(cover), "hero": False,
                        "launcher": "eglantine" if console == "switch" else "retroarch",
                    }, [*runner, path], cover
