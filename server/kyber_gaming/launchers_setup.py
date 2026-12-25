"""Default configuration of Steam, Heroic, RetroArch and Eglantine.

Everything here only fills in missing values: a setting changed by the user in
the application is never overwritten.
"""

import configparser
import glob
import json
import os
import re
import shutil

from . import config, migrate, roms

STEAM_ROOTS = (".steam/debian-installation", ".local/share/Steam")


def _home(*parts):
    return os.path.join(config.HOME, *parts)


def _games(*parts):
    return os.path.join(config.GAMES_DIR, *parts)


def _update_text(path, change, owner):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            before = f.read()
    except OSError:
        return
    after = change(before)
    if after != before:
        config.write_atomic(path, after.encode("utf-8", "surrogateescape"), 0o644, owner)


# --- Steam ---------------------------------------------------------------

def _label_library(text):
    label = _games("steam")
    text = re.sub(r'("label"\s+)"(?:|[^"\n]*nvidia[^"\n]*|/)"', lambda m: f'{m[1]}"{label}"', text)
    if '"label"' not in text:
        text = re.sub(
            r'("0"\s*\{[^}]*?"path"\s+"[^"]+")',
            lambda m: f'{m[1]}\n\t\t"label"\t\t"{label}"', text, count=1)
    return text


def steam_web_gpu(text, mode):
    """Set Steam's "GPU accelerated rendering in web views".

    auto: off on the first start, because Big Picture can show a black screen on some
    drivers, then whatever the user picks in Steam. on / off: always enforced."""
    value = "1" if mode == "on" else "0"
    for key in ("GPUAccelWebViewsV3", "GPUAccelWebViews"):
        pattern = rf'("{key}"\s+)"[01]"'
        if re.search(pattern, text):
            if mode in ("on", "off"):
                text = re.sub(pattern, lambda m: f'{m[1]}"{value}"', text)
        else:
            text = re.sub(r'("Steam"\s*\{)', lambda m: f'{m[1]}\n\t\t\t\t\t"{key}"\t\t"{value}"', text, count=1)
    return text


def configure_steam(owner):
    library = ('"libraryfolders"\n{\n\t"0"\n\t{\n'
               f'\t\t"path"\t\t"{_home(".local/share/Steam")}"\n'
               f'\t\t"label"\t\t"{_games("steam")}"\n\t}}\n}}\n')
    folders = [_home(root, "config") for root in STEAM_ROOTS] + [_games("steam/steamapps")]
    for folder in folders:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "libraryfolders.vdf")
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            config.write_atomic(path, library, 0o644, owner)
        else:
            _update_text(path, _label_library, owner)
    mode = os.environ.get("STEAM_GPU_WEBVIEWS", "auto").strip().lower()
    registries = {os.path.realpath(_home(d, "registry.vdf"))
                  for d in (".steam", ".steam/steam", *STEAM_ROOTS)}
    for path in registries:
        _update_text(path, lambda text: steam_web_gpu(text, mode), owner)


def clean_steam_locks():
    """Remove locks left by a Steam that did not exit cleanly. Call only when it is stopped."""
    paths = []
    for root in (*STEAM_ROOTS, ".steam/steam"):
        paths += glob.glob(_home(root, "config/htmlcache/Singleton*"))
    paths += [_home(".steam/debian-installation/.steam_exec_test.sh"),
              _home(".steam/debian-installation/steam.pid"), _home(".steam/steam.pid")]
    for path in paths:
        try:
            os.unlink(path)
        except OSError:
            pass


def clean_profile_locks():
    """Chrome and Heroic refuse a profile locked by another computer, and every new container
    has another host name. Nothing can use a profile while the container starts."""
    for path in glob.glob(_home(".config/*/Singleton*")):
        os.unlink(path)


# --- Heroic --------------------------------------------------------------

def configure_heroic(owner, size=None):
    path = _home(".config/heroic/config.json")
    data = config.read_json(path)
    if data is None:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            print(f"[setup] {path} is not valid JSON, leaving it untouched.")
            return
        data = {}
    before = json.dumps(data, sort_keys=True)
    install, prefixes = _games("heroic"), _games("heroic/prefixes")
    data.setdefault("defaultInstallPath", install)
    data.setdefault("winePrefix", prefixes)
    settings = data.setdefault("defaultSettings", {})
    settings.setdefault("defaultInstallPath", install)
    settings.setdefault("defaultWinePrefix", prefixes)
    settings.setdefault("winePrefix", prefixes)
    # The hub knows Heroic was closed only when it really exits.
    settings["exitToTray"] = settings["startInTray"] = data["exitToTray"] = False
    if size:
        data["windowBounds"] = {"x": 0, "y": 0, "width": size[0], "height": size[1], "maximized": True}
    if json.dumps(data, sort_keys=True) != before:
        config.write_json(path, data, 0o644, owner)

    path = _home(".config/legendary/config.ini")
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str
    try:
        ini.read(path, encoding="utf-8")
    except configparser.Error:
        return
    if not ini.has_option("Legendary", "install_dir"):
        if not ini.has_section("Legendary"):
            ini.add_section("Legendary")
        ini.set("Legendary", "install_dir", install)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            ini.write(f)
        os.chown(path, *owner)


# --- Emulators -----------------------------------------------------------

def configure_retroarch(owner):
    path = _games("retroarch/config/retroarch.cfg")
    assets = "/usr/share/libretro/assets"
    migrate.link(assets, _games("retroarch/config/assets"))
    if not os.path.exists(path):
        settings = {
            "video_fullscreen": "true",
            "video_windowed_fullscreen": "true",
            "video_driver": "gl",
            "audio_driver": "pulse",
            "menu_driver": "ozone",
            "assets_directory": assets,
            "rgui_browser_directory": _games("roms"),
            "content_directory": _games("roms"),
            "libretro_directory": _games("retroarch/cores"),
            "libretro_info_path": "/usr/share/libretro/info",
            "system_directory": _games("retroarch/system"),
            "savefile_directory": _games("retroarch/saves"),
            "savestate_directory": _games("retroarch/states"),
            "playlist_directory": _games("retroarch/playlists"),
            "thumbnails_directory": _games("retroarch/thumbnails"),
            "input_menu_toggle_gamepad_combo": "2",
            "input_enable_hotkey_btn": "8",
            "input_exit_emulator_btn": "9",
            "quit_press_twice": "false",
            "menu_show_online_updater": "true",
            "menu_show_core_updater": "true",
            "pause_nonactive": "false",
            "video_vsync": "true",
            "video_max_swapchain_images": "3",
        }
        config.write_atomic(path, "".join(f'{k} = "{v}"\n' for k, v in settings.items()), 0o644, owner)
    else:
        def fix_assets(text):
            m = re.search(r'^assets_directory\s*=\s*"([^"]*)"', text, re.M)
            if m and os.path.isdir(os.path.expanduser(m[1])):
                return text
            text = re.sub(r"^assets_directory\s*=.*\n?", "", text, flags=re.M)
            return text.rstrip("\n") + f'\nassets_directory = "{assets}"\n'
        _update_text(path, fix_assets, owner)
    # The cores of the image, next to those that the user downloads.
    for library in glob.glob(os.path.join(roms.SYSTEM_CORES, "*_libretro.so")):
        target = _games("retroarch/cores", os.path.basename(library))
        if not os.path.lexists(target):
            os.symlink(library, target)
    for bios in glob.glob(os.path.join(config.BIOS_DIR, "*")):
        if os.path.isfile(bios):
            migrate.link(bios, _games("retroarch/system", os.path.basename(bios)))


def configure_switch(owner):
    """Share keys with the emulator and point it at the game folders."""
    # Eglantine 1.1 renamed its folders. Links keep the data of earlier versions in use and
    # avoid its migration dialog, which needs a mouse.
    for base in (".config", ".local/share", ".cache"):
        folder, renamed = _home(base, "eden"), _home(base, "eglantine")
        os.makedirs(folder, exist_ok=True)
        if os.path.isdir(renamed) and not os.path.islink(renamed) and all(
                os.path.islink(os.path.join(root, name)) for root, _, names in os.walk(renamed) for name in names):
            shutil.rmtree(renamed)  # Only holds links to keys, which are made again below.
        if not os.path.lexists(renamed):
            os.symlink("eden", renamed)
    migrate.link(_games("roms/eglantine/games"), _games("roms/switch"))
    for source in (_games("roms/eglantine/keys"), config.BIOS_DIR):
        for key in glob.glob(os.path.join(source, "*.keys")):
            for folder in config.KEY_DIRS:
                os.makedirs(folder, exist_ok=True)
                target = os.path.join(folder, os.path.basename(key))
                if not os.path.exists(target):
                    if os.path.islink(target):
                        os.unlink(target)
                    os.symlink(key, target)
    path = _home(".config/eden/qt-config.ini")
    if not os.path.exists(path):
        config.write_atomic(path, (
            "[UI]\nfullscreen=true\nsingleWindowMode=true\n"
            "Paths\\gamedirs\\size=1\n"
            f"Paths\\gamedirs\\1\\path={_games('roms/eglantine/games')}\n"
            "Paths\\gamedirs\\1\\deep_scan=true\n"
            "Paths\\gamedirs\\1\\expanded=true\n"), 0o644, owner)
