"""The frame limit and the measurements of a game, made by MangoHud.

Every game starts with MangoHud, which stays invisible. It reads its file again whenever that
changes, so both can be changed while the game runs. It works for Vulkan, which Proton uses for
nearly every Windows game."""

import os
import re

from . import config, records

CONFIG_FILE = os.path.join(config.HOME, ".config/kyber-gaming/mangohud.conf")
# Emulators need the speed of their console, and the rest are not games.
WITHOUT = re.compile(r"rom-.*|moment-.*|retroarch|eglantine|browser|desktop|rom-manager")
MEASUREMENTS = ("fps", "frametime", "frame_timing", "gpu_stats", "gpu_temp", "vram", "cpu_stats", "ram")


def available(app):
    return os.environ.get("COUCHLANE_GAME_TOOLS", "true").strip().lower() not in ("false", "0", "no", "off") \
        and not WITHOUT.fullmatch(app)


def environment(app):
    if not available(app):
        return {}
    return {"MANGOHUD": "1", "MANGOHUD_CONFIGFILE": CONFIG_FILE}


def status(app):
    """The choices for a game, or None when it cannot have any."""
    return records.performance(app) if available(app) else None


def text(choice):
    shown = MEASUREMENTS if choice["overlay"] else ("no_display",)
    return "\n".join(("legacy_layout=0", f"fps_limit={choice['fps']}", *shown)) + "\n"


def apply(choice):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    # Not replaced by a new file: MangoHud watches this one.
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write(text(choice))
