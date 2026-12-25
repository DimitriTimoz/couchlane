"""Discover installed Steam and Heroic games, console games, and their local artwork.

Everything here is read-only and never downloads anything from the network.
Paths come from ``config.HOME`` and ``config.GAMES_DIR`` at call time.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import unquote, urlparse

from . import added, config, roms

CACHE_TTL = 5.0
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_VDF_DEPTH = 64

STEAM_BINARY = "/usr/games/steam"
HEROIC_BINARY = "/opt/Heroic/heroic"

STEAM_ROOT_CANDIDATES = (".steam/debian-installation", ".local/share/Steam")
HEROIC_REL_ROOT = ".config/heroic"

ID_RE = re.compile(r"^[a-z]+-[A-Za-z0-9_.-]{1,128}\Z")
APPID_RE = re.compile(r"^[0-9]+\Z")
MANIFEST_RE = re.compile(r"^appmanifest_([0-9]+)\.acf\Z")
SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]i?B|B)?\s*$", re.IGNORECASE)

SIZE_UNITS = {
    "": 1,
    "b": 1,
    "kb": 1000,
    "kib": 1024,
    "mb": 1000 ** 2,
    "mib": 1024 ** 2,
    "gb": 1000 ** 3,
    "gib": 1024 ** 3,
    "tb": 1000 ** 4,
    "tib": 1024 ** 4,
}

# Steam StateFlags bits.
STEAM_FLAG_FULLY_INSTALLED = 4
STEAM_FLAG_UPDATE_RUNNING = 1024
STEAM_FLAG_UPDATE_PAUSED = 2048
STEAM_FLAG_UPDATE_STARTED = 4096
STEAM_ACTIVE_UPDATE_FLAGS = (
    STEAM_FLAG_UPDATE_RUNNING | STEAM_FLAG_UPDATE_PAUSED | STEAM_FLAG_UPDATE_STARTED
)

STEAM_EXCLUDED_APPIDS = {"228980"}
STEAM_EXCLUDED_NAME_RE = re.compile(
    r"^(?:steam linux runtime|steamworks common redistributables|steamworks shared|"
    r"proton(?:\s|-|$)|ge-proton)",
    re.IGNORECASE,
)

STEAM_PORTRAIT_NAMES = (
    "library_600x900.jpg",
    "library_600x900.png",
    "library_capsule.jpg",
    "library_capsule.png",
    "library_600x900_2x.jpg",
    "library_600x900_2x.png",
)
STEAM_HEADER_NAMES = (
    "library_header.jpg",
    "library_header.png",
    "header.jpg",
    "header.png",
)
STEAM_HERO_NAMES = (
    "library_hero.jpg",
    "library_hero.png",
    "library_hero_2x.jpg",
    "library_hero_2x.png",
)
CUSTOM_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")

HEROIC_RUNNERS = {
    "epic": "legendary",
    "gog": "gog",
    "amazon": "nile",
    "sideload": "sideload",
}

_VDF_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str], _CacheEntry] = {}


@dataclass(frozen=True)
class _GameRecord:
    data: dict
    command: list[str] | None
    cover: str | None
    hero: str | None


@dataclass(frozen=True)
class _CacheEntry:
    timestamp: float
    signature: tuple
    games: list[dict]
    by_id: dict[str, _GameRecord]


# --- Generic helpers -----------------------------------------------------


def _inside(real_path: str, allowed_roots: list[str]) -> bool:
    for root in allowed_roots:
        if root == os.sep:
            if real_path != os.sep and real_path.startswith(os.sep):
                return True
        elif real_path.startswith(root + os.sep):
            return True
    return False


def _safe_file(path: object, allowed_roots: list[str]) -> str | None:
    """Return the real path when ``path`` is a non-empty regular file inside ``allowed_roots``."""
    if not isinstance(path, str) or not path or "\x00" in path or not allowed_roots:
        return None
    try:
        real = os.path.realpath(path)
        if not _inside(real, allowed_roots):
            return None
        st = os.stat(real)
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
            return None
        return real
    except OSError:
        return None


def _read_text(path: str, watched: set[str]) -> str | None:
    watched.add(path)
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
            return None
        with open(path, "rb") as f:
            fst = os.fstat(f.fileno())
            if not stat.S_ISREG(fst.st_mode) or fst.st_size > MAX_FILE_BYTES:
                return None
            raw = f.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            return None
        return raw.decode("utf-8-sig", errors="replace")
    except (OSError, UnicodeError):
        return None


def _read_json(path: str, watched: set[str]) -> object:
    text = _read_text(path, watched)
    if text is None:
        return None
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _to_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        return value if value >= 0 else default
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value >= 0 else default
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            parsed = int(text)
            return parsed if parsed >= 0 else default
        except ValueError:
            try:
                parsed_f = float(text)
                return int(parsed_f) if math.isfinite(parsed_f) and parsed_f >= 0 else default
            except ValueError:
                return default
    return default


def _parse_size(value: object) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value if value >= 0 else 0
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value >= 0 else 0
    if isinstance(value, str):
        m = SIZE_RE.match(value)
        if not m:
            return 0
        try:
            number = float(m.group(1))
        except ValueError:
            return 0
        if not math.isfinite(number) or number < 0:
            return 0
        unit = (m.group(2) or "").lower()
        multiplier = SIZE_UNITS.get(unit, 0)
        return int(number * multiplier) if multiplier else 0
    return 0


def _parse_timestamp(value: object) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return 0
        if value < 0:
            return 0
        if value > 1e12:
            value /= 1000.0
        try:
            return int(value)
        except (OverflowError, ValueError):
            return 0
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return _to_int(text, 0)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            ts = int(dt.timestamp())
        except (OverflowError, OSError, ValueError):
            return 0
        return ts if ts >= 0 else 0
    return 0


def _valid_id(game_id: str) -> bool:
    if not ID_RE.fullmatch(game_id):
        return False
    _, app_name = game_id.split("-", 1)
    return app_name not in (".", "..")


def _ci_get(mapping: dict, key: str, default=None):
    if key in mapping:
        return mapping[key]
    lower = key.lower()
    for k, v in mapping.items():
        if isinstance(k, str) and k.lower() == lower:
            return v
    return default


def _ci_path(mapping: dict, *keys: str) -> dict | None:
    cur: object = mapping
    for key in keys:
        if not isinstance(cur, dict):
            return None
        cur = _ci_get(cur, key)
    return cur if isinstance(cur, dict) else None


def _file_signature(paths: set[str]) -> tuple:
    items = []
    for path in sorted(paths):
        try:
            st = os.stat(path)
            items.append((path, st.st_mtime_ns, st.st_size, st.st_mode))
        except OSError:
            items.append((path, None, None, None))
    return tuple(items)


# --- VDF text parser -----------------------------------------------------


def _parse_vdf(text: str) -> dict | None:
    """Parse Valve's text KeyValues (VDF/ACF) format without recursion.

    Returns ``None`` on malformed syntax (unterminated string, unbalanced braces,
    excessive nesting). Supports ``//`` comments and escaped characters in quotes.
    """
    n = len(text)
    pos = 0

    def skip_ws_and_comments() -> None:
        nonlocal pos
        while pos < n:
            ch = text[pos]
            if ch in " \t\r\n\f\v":
                pos += 1
            elif ch == "/" and pos + 1 < n and text[pos + 1] == "/":
                pos += 2
                while pos < n and text[pos] != "\n":
                    pos += 1
            else:
                break

    def read_string() -> str | None:
        nonlocal pos
        if pos >= n:
            return None
        ch = text[pos]
        if ch == '"':
            pos += 1
            chunks: list[str] = []
            start = pos
            while pos < n:
                c = text[pos]
                if c == "\\":
                    chunks.append(text[start:pos])
                    pos += 1
                    if pos >= n:
                        return None
                    esc = text[pos]
                    chunks.append(_VDF_ESCAPES.get(esc, esc))
                    pos += 1
                    start = pos
                elif c == '"':
                    chunks.append(text[start:pos])
                    pos += 1
                    return "".join(chunks)
                else:
                    pos += 1
            return None
        if ch in "{}":
            return None
        start = pos
        while pos < n and text[pos] not in ' \t\r\n\f\v{}"':
            if text[pos] == "/" and pos + 1 < n and text[pos + 1] == "/":
                break
            pos += 1
        return text[start:pos] if pos > start else None

    root: dict = {}
    stack: list[dict] = [root]

    while True:
        skip_ws_and_comments()
        if pos >= n:
            break
        if text[pos] == "}":
            pos += 1
            if len(stack) == 1:
                return None
            stack.pop()
            continue
        if text[pos] == "{":
            return None
        key = read_string()
        if key is None:
            return None
        skip_ws_and_comments()
        if pos >= n:
            return None
        if text[pos] == "{":
            if len(stack) >= MAX_VDF_DEPTH:
                return None
            pos += 1
            current = stack[-1]
            existing = current.get(key)
            if isinstance(existing, dict):
                child = existing
            else:
                child = {}
                current[key] = child
            stack.append(child)
        elif text[pos] == "}":
            return None
        else:
            value = read_string()
            if value is None:
                return None
            stack[-1][key] = value

    if len(stack) != 1:
        return None
    return root


# --- Steam discovery -----------------------------------------------------


def _steam_roots(watched: set[str]) -> list[str]:
    roots: list[str] = []
    seen: set[str] = set()
    for rel in STEAM_ROOT_CANDIDATES:
        candidate = os.path.join(config.HOME, rel)
        watched.add(candidate)
        if not os.path.isdir(candidate):
            continue
        real = os.path.realpath(candidate)
        if real not in seen:
            seen.add(real)
            roots.append(real)
    return roots


def _steam_libraries(roots: list[str], watched: set[str]) -> list[str]:
    libraries: list[str] = []
    seen: set[str] = set()

    def add_lib(path: str) -> None:
        watched.add(path)
        if not os.path.isdir(path):
            return
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            libraries.append(real)

    for root in roots:
        add_lib(root)
        for rel in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
            vdf_path = os.path.join(root, rel)
            text = _read_text(vdf_path, watched)
            if text is None:
                continue
            parsed = _parse_vdf(text)
            if not isinstance(parsed, dict):
                continue
            folders = _ci_get(parsed, "libraryfolders")
            if not isinstance(folders, dict):
                continue
            for key, entry in folders.items():
                lib_path: object = None
                if isinstance(entry, dict):
                    lib_path = _ci_get(entry, "path")
                elif isinstance(entry, str) and isinstance(key, str) and key.isdigit():
                    lib_path = entry
                if isinstance(lib_path, str) and lib_path.strip():
                    add_lib(lib_path.strip())
    return libraries


def _steam_userdata_dirs(roots: list[str], watched: set[str]) -> list[str]:
    dirs: list[str] = []
    seen: set[str] = set()
    for root in roots:
        userdata = os.path.join(root, "userdata")
        watched.add(userdata)
        try:
            with os.scandir(userdata) as entries:
                names = sorted(e.name for e in entries if e.name.isdigit())
        except OSError:
            continue
        for name in names:
            path = os.path.join(userdata, name)
            watched.add(path)
            if not os.path.isdir(path):
                continue
            real = os.path.realpath(path)
            if real not in seen:
                seen.add(real)
                dirs.append(real)
    return dirs


def _steam_playtime(userdata_dirs: list[str], watched: set[str]) -> dict[str, tuple[int, int]]:
    """Return ``{appid: (last_played_seconds, total_seconds)}`` from ``localconfig.vdf``."""
    playtime: dict[str, tuple[int, int]] = {}
    for user_dir in userdata_dirs:
        cfg_path = os.path.join(user_dir, "config", "localconfig.vdf")
        text = _read_text(cfg_path, watched)
        if text is None:
            continue
        parsed = _parse_vdf(text)
        if not isinstance(parsed, dict):
            continue
        apps = _ci_path(parsed, "UserLocalConfigStore", "Software", "Valve", "Steam", "apps")
        if not isinstance(apps, dict):
            continue
        for appid, info in apps.items():
            if not isinstance(appid, str) or not APPID_RE.fullmatch(appid) or not isinstance(info, dict):
                continue
            last_played = _to_int(_ci_get(info, "LastPlayed"), 0)
            minutes = _to_int(_ci_get(info, "Playtime"), 0)
            seconds = minutes * 60
            prev_last, prev_sec = playtime.get(appid, (0, 0))
            playtime[appid] = (max(prev_last, last_played), max(prev_sec, seconds))
    return playtime


def _is_steam_tool(appid: str, name: str, installdir: str) -> bool:
    if appid in STEAM_EXCLUDED_APPIDS:
        return True
    if STEAM_EXCLUDED_NAME_RE.match(name.strip()):
        return True
    if installdir.strip().lower() == "steamworks shared":
        return True
    return False


def _steam_artwork_in_dir(
    app_dir: str,
    names: tuple[str, ...],
    allowed_roots: list[str],
    watched: set[str],
) -> str | None:
    watched.add(app_dir)
    if not os.path.isdir(app_dir):
        return None
    for name in names:
        candidate = os.path.join(app_dir, name)
        found = _safe_file(candidate, allowed_roots)
        if found:
            watched.add(found)
            return found
    try:
        with os.scandir(app_dir) as entries:
            subdirs = sorted(
                e.name for e in entries if e.is_dir(follow_symlinks=True)
            )
    except OSError:
        return None
    for sub in subdirs:
        sub_dir = os.path.join(app_dir, sub)
        watched.add(sub_dir)
        for name in names:
            candidate = os.path.join(sub_dir, name)
            found = _safe_file(candidate, allowed_roots)
            if found:
                watched.add(found)
                return found
    return None


def _steam_legacy_artwork(
    cache_dir: str,
    appid: str,
    names: tuple[str, ...],
    allowed_roots: list[str],
    watched: set[str],
) -> str | None:
    for name in names:
        candidate = os.path.join(cache_dir, f"{appid}_{name}")
        found = _safe_file(candidate, allowed_roots)
        if found:
            watched.add(found)
            return found
    return None


def _steam_artwork(
    appid: str,
    kind: str,
    roots: list[str],
    userdata_dirs: list[str],
    watched: set[str],
) -> str | None:
    suffix = "p" if kind == "cover" else "_hero"
    for user_dir in userdata_dirs:
        grid_dir = os.path.join(user_dir, "config", "grid")
        watched.add(grid_dir)
        if not os.path.isdir(grid_dir):
            continue
        for ext in CUSTOM_EXTENSIONS:
            candidate = os.path.join(grid_dir, f"{appid}{suffix}{ext}")
            found = _safe_file(candidate, roots)
            if found:
                watched.add(found)
                return found

    if kind == "cover":
        for root in roots:
            cache_dir = os.path.join(root, "appcache", "librarycache")
            watched.add(cache_dir)
            app_dir = os.path.join(cache_dir, appid)
            found = _steam_artwork_in_dir(app_dir, STEAM_PORTRAIT_NAMES, roots, watched)
            if found:
                return found
            found = _steam_legacy_artwork(cache_dir, appid, STEAM_PORTRAIT_NAMES, roots, watched)
            if found:
                return found
        for root in roots:
            cache_dir = os.path.join(root, "appcache", "librarycache")
            app_dir = os.path.join(cache_dir, appid)
            found = _steam_artwork_in_dir(app_dir, STEAM_HEADER_NAMES, roots, watched)
            if found:
                return found
            found = _steam_legacy_artwork(cache_dir, appid, STEAM_HEADER_NAMES, roots, watched)
            if found:
                return found
        return None

    for root in roots:
        cache_dir = os.path.join(root, "appcache", "librarycache")
        watched.add(cache_dir)
        app_dir = os.path.join(cache_dir, appid)
        found = _steam_artwork_in_dir(app_dir, STEAM_HERO_NAMES, roots, watched)
        if found:
            return found
        found = _steam_legacy_artwork(cache_dir, appid, STEAM_HERO_NAMES, roots, watched)
        if found:
            return found
    return None


def _scan_steam(watched: set[str]) -> list[_GameRecord]:
    roots = _steam_roots(watched)
    if not roots:
        return []
    libraries = _steam_libraries(roots, watched)
    userdata_dirs = _steam_userdata_dirs(roots, watched)
    playtime = _steam_playtime(userdata_dirs, watched)

    seen_appids: dict[str, _GameRecord] = {}
    for library in libraries:
        steamapps = os.path.join(library, "steamapps")
        watched.add(steamapps)
        try:
            with os.scandir(steamapps) as entries:
                manifests = sorted(
                    (m.group(1), e.path)
                    for e in entries
                    if (m := MANIFEST_RE.fullmatch(e.name))
                )
        except OSError:
            continue

        for file_appid, manifest_path in manifests:
            text = _read_text(manifest_path, watched)
            if text is None:
                continue
            parsed = _parse_vdf(text)
            if not isinstance(parsed, dict):
                continue
            state = _ci_get(parsed, "AppState")
            if not isinstance(state, dict):
                continue

            raw_appid = _ci_get(state, "appid", file_appid)
            appid = str(raw_appid).strip() if raw_appid is not None else file_appid
            if not APPID_RE.fullmatch(appid):
                continue
            game_id = f"steam-{appid}"
            if not _valid_id(game_id):
                continue

            raw_name = _ci_get(state, "name")
            name = raw_name.strip() if isinstance(raw_name, str) else ""
            raw_installdir = _ci_get(state, "installdir")
            installdir = raw_installdir.strip() if isinstance(raw_installdir, str) else ""
            if not name or _is_steam_tool(appid, name, installdir):
                continue

            state_flags = _to_int(_ci_get(state, "StateFlags"), 0)
            installed = bool(state_flags & STEAM_FLAG_FULLY_INSTALLED)
            bytes_to_dl = _to_int(_ci_get(state, "BytesToDownload"), 0)
            bytes_dl = _to_int(_ci_get(state, "BytesDownloaded"), 0)
            downloading = (
                not installed
                or bool(state_flags & STEAM_ACTIVE_UPDATE_FLAGS)
                or (0 < bytes_dl < bytes_to_dl)
            )
            if downloading and bytes_to_dl > 0:
                progress: int | None = max(0, min(100, (bytes_dl * 100) // bytes_to_dl))
            elif not installed:
                progress = 0
            else:
                progress = None

            size = _to_int(_ci_get(state, "SizeOnDisk"), 0)
            manifest_last = _to_int(_ci_get(state, "LastPlayed"), 0)
            cfg_last, seconds = playtime.get(appid, (0, 0))
            last_played = max(manifest_last, cfg_last)

            existing = seen_appids.get(appid)
            if existing is not None:
                if existing.data["installed"] or not installed:
                    continue

            cover = _steam_artwork(appid, "cover", roots, userdata_dirs, watched)
            hero = _steam_artwork(appid, "hero", roots, userdata_dirs, watched)
            data = {
                "id": game_id,
                "store": "steam",
                "name": name,
                "size": size,
                "last_played": last_played,
                "seconds": seconds,
                "installed": installed,
                "progress": progress,
                "cover": cover is not None,
                "hero": hero is not None,
                "launcher": "steam",
            }
            cmd = [STEAM_BINARY, "-silent", f"steam://rungameid/{appid}"] if installed else None
            seen_appids[appid] = _GameRecord(data=data, command=cmd, cover=cover, hero=hero)

    return list(seen_appids.values())


# --- Heroic discovery ----------------------------------------------------


def _heroic_installed_map(path: str, id_keys: tuple[str, ...], watched: set[str]) -> dict[str, dict]:
    raw = _read_json(path, watched)
    result: dict[str, dict] = {}
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        nested = raw.get("installed")
        if isinstance(nested, list):
            items = nested
        else:
            for key, value in raw.items():
                if isinstance(key, str) and isinstance(value, dict):
                    result[key] = value
            return result
    else:
        return result

    for item in items:
        if not isinstance(item, dict):
            continue
        app_name = ""
        for key in id_keys:
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                app_name = val.strip()
                break
        if app_name:
            result[app_name] = item
    return result


def _heroic_library_map(path: str, list_key: str, watched: set[str]) -> dict[str, dict]:
    raw = _read_json(path, watched)
    if not isinstance(raw, dict):
        return {}
    items = raw.get(list_key)
    if not isinstance(items, list):
        return {}
    result: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        app_name = item.get("app_name")
        if isinstance(app_name, str) and app_name.strip():
            result[app_name.strip()] = item
    return result


def _heroic_playtime(heroic_root: str, watched: set[str]) -> dict[str, tuple[int, int]]:
    raw = _read_json(os.path.join(heroic_root, "store", "timestamp.json"), watched)
    if not isinstance(raw, dict):
        return {}
    result: dict[str, tuple[int, int]] = {}
    for app_name, entry in raw.items():
        if not isinstance(app_name, str) or not isinstance(entry, dict):
            continue
        last_played = _parse_timestamp(entry.get("lastPlayed"))
        minutes = entry.get("totalPlayed")
        if isinstance(minutes, bool) or minutes is None:
            seconds = 0
        else:
            try:
                val = float(minutes)
                seconds = int(val * 60) if math.isfinite(val) and val >= 0 else 0
            except (OverflowError, TypeError, ValueError):
                seconds = 0
        result[app_name] = (last_played, seconds)
    return result


def _heroic_resolve_art(
    value: object,
    store: str,
    heroic_root: str,
    allowed_roots: list[str],
    watched: set[str],
) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    lower = raw.lower()
    if lower.startswith("file://"):
        if store != "sideload":
            return None
        parsed = urlparse(raw)
        if parsed.netloc not in ("", "localhost"):
            return None
        local_path = unquote(parsed.path)
        found = _safe_file(local_path, allowed_roots)
        if found:
            watched.add(found)
        return found
    if lower.startswith("http://") or lower.startswith("https://"):
        cache_dir = os.path.join(heroic_root, "images-cache")
        watched.add(cache_dir)
        # The library page of Heroic asks for reduced pictures, other pages for the original.
        for suffix in ("", "?h=400&resize=1&w=300"):
            digest = hashlib.sha256((raw + suffix).encode("utf-8")).hexdigest()
            found = _safe_file(os.path.join(cache_dir, digest), allowed_roots)
            if found:
                watched.add(found)
                return found
    return None


def _heroic_artwork(
    entry: dict,
    kind: str,
    store: str,
    heroic_root: str,
    allowed_roots: list[str],
    watched: set[str],
) -> str | None:
    keys = ("art_square",) if kind == "cover" else ("art_background", "art_cover")
    for key in keys:
        found = _heroic_resolve_art(entry.get(key), store, heroic_root, allowed_roots, watched)
        if found:
            return found
    return None


def _build_heroic_record(
    store: str,
    app_name: str,
    entry: dict,
    inst: dict | None,
    playtime: dict[str, tuple[int, int]],
    heroic_root: str,
    allowed_roots: list[str],
    watched: set[str],
) -> _GameRecord | None:
    game_id = f"{store}-{app_name}"
    if not _valid_id(game_id):
        return None
    if entry.get("is_dlc") or (inst and inst.get("is_dlc")):
        return None

    title = entry.get("title")
    if not isinstance(title, str) or not title.strip():
        title = inst.get("title") if inst else None
    name = title.strip() if isinstance(title, str) and title.strip() else app_name

    size = 0
    if inst:
        size = _parse_size(inst.get("install_size")) or _parse_size(inst.get("size"))
    if not size:
        install_meta = entry.get("install")
        if isinstance(install_meta, dict):
            size = _parse_size(install_meta.get("install_size")) or _parse_size(install_meta.get("size"))

    last_played, seconds = playtime.get(app_name, (0, 0))
    cover = _heroic_artwork(entry, "cover", store, heroic_root, allowed_roots, watched)
    hero = _heroic_artwork(entry, "hero", store, heroic_root, allowed_roots, watched)
    runner = HEROIC_RUNNERS[store]
    data = {
        "id": game_id,
        "store": store,
        "name": name,
        "size": size,
        "last_played": last_played,
        "seconds": seconds,
        "installed": True,
        "progress": None,
        "cover": cover is not None,
        "hero": hero is not None,
        "launcher": "heroic",
    }
    cmd = [
        HEROIC_BINARY,
        "--no-gui",
        "--no-sandbox",
        f"heroic://launch?appName={app_name}&runner={runner}",
    ]
    return _GameRecord(data=data, command=cmd, cover=cover, hero=hero)


def _scan_heroic(watched: set[str]) -> list[_GameRecord]:
    candidate = os.path.join(config.HOME, HEROIC_REL_ROOT)
    watched.add(candidate)
    if not os.path.isdir(candidate):
        return []
    heroic_root = os.path.realpath(candidate)
    allowed_roots = [heroic_root]
    watched.add(os.path.join(heroic_root, "images-cache"))
    playtime = _heroic_playtime(heroic_root, watched)

    records: dict[str, _GameRecord] = {}

    stores = (
        ("epic", "store_cache/legendary_library.json", "library",
         "legendaryConfig/legendary/installed.json", ("app_name", "appName")),
        ("gog", "store_cache/gog_library.json", "games",
         "gog_store/installed.json", ("appName", "app_name")),
        ("amazon", "store_cache/nile_library.json", "library",
         "nile_config/nile/installed.json", ("id", "app_name", "appName")),
    )
    for store, lib_rel, list_key, inst_rel, id_keys in stores:
        library_map = _heroic_library_map(os.path.join(heroic_root, lib_rel), list_key, watched)
        installed_map = _heroic_installed_map(os.path.join(heroic_root, inst_rel), id_keys, watched)
        for app_name, inst in installed_map.items():
            entry = library_map.get(app_name, {})
            rec = _build_heroic_record(
                store, app_name, entry, inst, playtime, heroic_root, allowed_roots, watched
            )
            if rec is not None:
                records[rec.data["id"]] = rec

    sideload_map = _heroic_library_map(
        os.path.join(heroic_root, "sideload_apps", "library.json"), "games", watched
    )
    for app_name, entry in sideload_map.items():
        if entry.get("is_installed") is False:
            continue
        rec = _build_heroic_record(
            "sideload", app_name, entry, None, playtime, heroic_root, allowed_roots, watched
        )
        if rec is not None:
            records[rec.data["id"]] = rec

    return list(records.values())


def _scan_roms(watched: set[str]) -> list[_GameRecord]:
    return [_GameRecord(data=data, command=command, cover=cover, hero=None)
            for data, command, cover in roms.scan(watched)]


def _scan_added(watched: set[str]) -> list[_GameRecord]:
    return [_GameRecord(data=data, command=command, cover=cover, hero=None)
            for data, command, cover in added.scan(watched)]


# --- Public API and cache ------------------------------------------------


def _load() -> _CacheEntry:
    cache_key = (config.HOME, config.GAMES_DIR)
    now = time.monotonic()

    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached is not None and (now - cached.timestamp) < CACHE_TTL:
            watched_paths = {item[0] for item in cached.signature}
            if _file_signature(watched_paths) == cached.signature:
                return cached

    watched: set[str] = set()
    by_id: dict[str, _GameRecord] = {}

    for scanner in (_scan_steam, _scan_heroic, _scan_roms, _scan_added):
        try:
            for rec in scanner(watched):
                by_id[rec.data["id"]] = rec
        except Exception:
            continue

    records = sorted(
        by_id.values(),
        key=lambda r: (-r.data["last_played"], r.data["name"].casefold(), r.data["id"]),
    )
    entry = _CacheEntry(
        timestamp=time.monotonic(),
        signature=_file_signature(watched),
        games=[r.data for r in records],
        by_id=by_id,
    )
    with _CACHE_LOCK:
        _CACHE[cache_key] = entry
    return entry


def games() -> list[dict]:
    """List installed games of every kind, newest played first then by name."""
    return [dict(item) for item in _load().games]


def command(game_id: str) -> list[str] | None:
    """Command line to start a game, or ``None`` when unknown or not installed."""
    if not isinstance(game_id, str) or not _valid_id(game_id):
        return None
    rec = _load().by_id.get(game_id)
    if rec is None or not rec.data["installed"] or rec.command is None:
        return None
    return list(rec.command)


def artwork(game_id: str, kind: str) -> str | None:
    """Absolute path of a local cover or hero image, or ``None``."""
    if not isinstance(game_id, str) or not _valid_id(game_id):
        return None
    if kind not in ("cover", "hero"):
        return None
    rec = _load().by_id.get(game_id)
    if rec is None:
        return None
    return rec.cover if kind == "cover" else rec.hero
