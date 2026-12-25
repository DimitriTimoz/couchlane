"""Automatic backups and restores of game saves using Ludusavi."""

import copy
import datetime
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import config

BACKUP_TIMEOUT = 15 * 60
LIST_TIMEOUT = 60
RESTORE_TIMEOUT = 15 * 60
DEFAULT_FULL_RETENTION = 5
DEFAULT_DIFF_RETENTION = 0
LUDUSAVI_FALLBACK = "/usr/local/bin/ludusavi"
MANIFEST_NAME = "manifest.yaml"

_lock = threading.Lock()
_state = {
    "running": False,
    "finished": 0,
    "error": None,
    "games": 0,
    "bytes": 0,
}
_restoring = False
_cache = {
    "valid": False,
    "folder": None,
    "data": [],
}


class SavesError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def FOLDER():
    """Directory inside the persistent games volume where Ludusavi stores backups."""
    return os.path.join(config.GAMES_DIR, "saves", "backups")


def _config_dir():
    return os.path.join(config.HOME, ".config", "kyber-gaming", "ludusavi")


def _config_path():
    return os.path.join(_config_dir(), "config.yaml")


def _binary():
    found = shutil.which("ludusavi")
    if found:
        return found
    if os.path.isfile(LUDUSAVI_FALLBACK) and os.access(LUDUSAVI_FALLBACK, os.X_OK):
        return LUDUSAVI_FALLBACK
    return None


def _manifest_exists():
    return os.path.isfile(os.path.join(_config_dir(), MANIFEST_NAME))


def _inside(base, path):
    base_real = os.path.realpath(base)
    path_real = os.path.realpath(path)
    return path_real == base_real or path_real.startswith(base_real.rstrip("/") + "/")


def _env():
    env = dict(os.environ)
    env["HOME"] = config.HOME
    return env


def _priority_prefix():
    prefix = []
    nice = shutil.which("nice")
    if nice:
        prefix += [nice, "-n", "19"]
    ionice = shutil.which("ionice")
    if ionice:
        prefix += [ionice, "-c", "3"]
    return prefix


def _invalidate_cache():
    with _lock:
        _cache["valid"] = False
        _cache["folder"] = None
        _cache["data"] = []


def _default_roots():
    return [
        {"path": os.path.join(config.HOME, ".steam/debian-installation"), "store": "steam"},
        {"path": os.path.join(config.HOME, ".config/heroic"), "store": "heroic"},
        {"path": os.path.join(config.HOME, ".config/legendary"), "store": "legendary"},
        {"path": os.path.join(config.GAMES_DIR, "retroarch"), "store": "other"},
        {"path": os.path.join(config.GAMES_DIR, "steam"), "store": "steam"},
        {"path": os.path.join(config.GAMES_DIR, "heroic"), "store": "other"},
        {"path": os.path.join(config.GAMES_DIR, "added/*/prefix"), "store": "otherWine"},
    ]


def _default_custom_games():
    return [
        {
            "name": "RetroArch",
            "integration": "override",
            "files": [
                os.path.join(config.GAMES_DIR, "retroarch/saves"),
                os.path.join(config.GAMES_DIR, "retroarch/states"),
            ],
            "registry": [],
            "installDir": [],
            "winePrefix": [],
        },
        {
            "name": "Eglantine",
            "integration": "override",
            "files": [
                os.path.join(config.HOME, ".local/share/eden/nand/user/save"),
            ],
            "registry": [],
            "installDir": [],
            "winePrefix": [],
        },
    ]


def _default_config():
    folder = FOLDER()
    return {
        "release": {
            "check": False,
        },
        "roots": _default_roots(),
        "backup": {
            "path": folder,
            "retention": {
                "full": DEFAULT_FULL_RETENTION,
                "differential": DEFAULT_DIFF_RETENTION,
            },
            "format": {
                "chosen": "zip",
                "zip": {
                    "compression": "zstd",
                },
            },
        },
        "restore": {
            "path": folder,
        },
        "cloud": {
            "remote": None,
            "synchronize": False,
        },
        "customGames": _default_custom_games(),
    }


def configure(owner=None):
    """Write the configuration of Ludusavi. Couchlane owns this file: JSON is also valid YAML."""
    os.makedirs(FOLDER(), exist_ok=True)
    os.makedirs(_config_dir(), exist_ok=True)
    path = _config_path()
    config.write_atomic(path, json.dumps(_default_config(), indent=2) + "\n", 0o644, owner)
    return path


# --- Subprocess helpers --------------------------------------------------

def _parse_api_json(stdout):
    text = (stdout or "").strip()
    if not text:
        raise SavesError("Ludusavi returned empty output", 500)
    try:
        data = json.loads(text)
    except ValueError as e:
        raise SavesError("Ludusavi returned invalid JSON", 500) from e
    if not isinstance(data, dict):
        raise SavesError("Ludusavi returned unexpected output", 500)
    return data


def _stderr_summary(stderr):
    text = " ".join((stderr or "").split())
    return text[-300:] if text else ""


def _failed_games_message(data):
    errors = data.get("errors")
    if not isinstance(errors, dict):
        return None
    if errors.get("someGamesFailed"):
        games = data.get("games")
        failed = []
        if isinstance(games, dict):
            failed = [name for name, info in games.items() if isinstance(info, dict) and info.get("failed")]
        if failed:
            return f"Backup or restore failed for: {', '.join(failed)}"
        return "Some games failed during the Ludusavi operation"
    return None


def _run_ludusavi(args, timeout, low_priority=False):
    binary = _binary()
    if not binary:
        raise SavesError("Ludusavi is not installed on the server", 503)
    cmd = (_priority_prefix() if low_priority else []) + [
        binary,
        "--config",
        _config_dir(),
        "--no-interactive",
        *args,
    ]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        env=_env(),
        stdin=subprocess.DEVNULL,
    )


def _manifest_flags():
    if _manifest_exists():
        return ["--try-manifest-update"]
    return []


def _parse_timestamp(value):
    if not isinstance(value, str) or not value:
        return 0
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return 0


def _entry_size(backup_path, backup_id):
    if not isinstance(backup_path, str) or not isinstance(backup_id, str):
        return 0
    if not backup_id or backup_id in (".", "..") or "/" in backup_id or "\\" in backup_id:
        return 0
    folder = FOLDER()
    if not _inside(folder, backup_path):
        return 0
    candidate = os.path.join(backup_path, backup_id)
    if not os.path.lexists(candidate) or os.path.islink(candidate):
        return 0
    if not _inside(folder, candidate):
        return 0
    try:
        if os.path.isfile(candidate):
            return os.path.getsize(candidate)
        if os.path.isdir(candidate):
            total = 0
            for root, _, files in os.walk(candidate, followlinks=False):
                for name in files:
                    item = os.path.join(root, name)
                    if not os.path.islink(item) and _inside(folder, item):
                        try:
                            total += os.path.getsize(item)
                        except OSError:
                            pass
            return total
    except OSError:
        return 0
    return 0


def _extract_overall(data):
    overall = data.get("overall")
    if not isinstance(overall, dict):
        return 0, 0
    games = overall.get("processedGames", 0)
    size = overall.get("processedBytes", 0)
    if not isinstance(games, int) or isinstance(games, bool):
        games = 0
    if not isinstance(size, int) or isinstance(size, bool):
        size = 0
    return games, size


# --- Public API ----------------------------------------------------------

def status():
    """Return current backup status."""
    with _lock:
        return {
            "available": _binary() is not None,
            "running": bool(_state["running"]),
            "finished": int(_state["finished"]),
            "error": _state["error"],
            "games": int(_state["games"]),
            "bytes": int(_state["bytes"]),
        }


def _backup_worker():
    error = None
    games = 0
    size = 0
    try:
        configure()
        args = [*_manifest_flags(), "backup", "--force", "--no-cloud-sync", "--api"]
        res = _run_ludusavi(args, timeout=BACKUP_TIMEOUT, low_priority=True)
        parsed = None
        if (res.stdout or "").strip():
            try:
                parsed = _parse_api_json(res.stdout)
                games, size = _extract_overall(parsed)
            except SavesError as e:
                if res.returncode == 0:
                    error = str(e)
        if res.returncode != 0:
            detail = _stderr_summary(res.stderr)
            if not detail and parsed:
                detail = _failed_games_message(parsed) or ""
            if not detail:
                detail = f"Ludusavi exited with status {res.returncode}"
            error = detail
        elif error is None:
            if parsed is None:
                error = "Ludusavi returned empty output"
            else:
                error = _failed_games_message(parsed)
    except subprocess.TimeoutExpired:
        error = "Backup timed out after 15 minutes"
    except SavesError as e:
        error = str(e)
    except OSError as e:
        error = f"Backup failed: {e}"
    finally:
        finished = int(time.time())
        with _lock:
            _state["running"] = False
            _state["finished"] = finished
            _state["error"] = error
            _state["games"] = games
            _state["bytes"] = size
            _cache["valid"] = False
            _cache["folder"] = None
            _cache["data"] = []


def start_backup():
    """Start a full save backup in a background thread. Returns False if unavailable or busy."""
    with _lock:
        if _state["running"] or _restoring:
            return False
        if not _binary():
            _state["error"] = "Ludusavi is not installed on the server"
            return False
        _state["running"] = True
        _state["error"] = None
    thread = threading.Thread(target=_backup_worker, name="ludusavi-backup", daemon=True)
    thread.start()
    return True


def backups():
    """Return available backups grouped by game, newest first, cached until the next backup ends."""
    folder = FOLDER()
    with _lock:
        if _cache["valid"] and _cache["folder"] == folder:
            return copy.deepcopy(_cache["data"])

    try:
        res = _run_ludusavi(["backups", "--api"], timeout=LIST_TIMEOUT, low_priority=False)
    except subprocess.TimeoutExpired as e:
        raise SavesError("Timed out while listing backups", 504) from e
    except OSError as e:
        raise SavesError(f"Failed to list backups: {e}", 500) from e

    if res.returncode != 0:
        detail = _stderr_summary(res.stderr) or f"Ludusavi exited with status {res.returncode}"
        raise SavesError(detail, 500)

    data = _parse_api_json(res.stdout)
    games_map = data.get("games")
    if not isinstance(games_map, dict):
        raise SavesError("Ludusavi returned invalid backups list", 500)

    result = []
    for title, info in games_map.items():
        if not isinstance(title, str) or not isinstance(info, dict):
            continue
        raw_backups = info.get("backups")
        if not isinstance(raw_backups, list):
            continue
        backup_path = info.get("backupPath")
        entries = []
        for item in raw_backups:
            if not isinstance(item, dict):
                continue
            backup_id = item.get("name")
            if not isinstance(backup_id, str) or not backup_id:
                continue
            entries.append({
                "id": backup_id,
                "when": _parse_timestamp(item.get("when")),
                "bytes": _entry_size(backup_path, backup_id),
            })
        entries.sort(key=lambda b: (b["when"], b["id"]), reverse=True)
        result.append({"game": title, "backups": entries})

    result.sort(key=lambda g: g["game"].lower())
    with _lock:
        _cache["valid"] = True
        _cache["folder"] = folder
        _cache["data"] = copy.deepcopy(result)
    return result


def restore(game, backup_id):
    """Safely back up ``game`` and then restore the exact ``backup_id``."""
    global _restoring
    if not isinstance(game, str) or not game.strip():
        raise SavesError("A game title is required", 400)
    if not isinstance(backup_id, str) or not backup_id.strip():
        raise SavesError("A backup ID is required", 400)

    with _lock:
        if _state["running"] or _restoring:
            raise SavesError("A backup is currently running", 409)
        _restoring = True

    try:
        available = backups()
        game_entry = next((entry for entry in available if entry["game"] == game), None)
        if game_entry is None:
            raise SavesError("Game backup not found", 404)
        if not any(item["id"] == backup_id for item in game_entry["backups"]):
            raise SavesError("Backup not found", 404)

        configure()
        # Keep enough full backups during the safety snapshot so the target backup is never pruned.
        full_limit = max(DEFAULT_FULL_RETENTION + 1, min(255, len(game_entry["backups"]) + 1))
        safety_args = [
            *_manifest_flags(),
            "backup",
            "--force",
            "--no-cloud-sync",
            "--full-limit",
            str(full_limit),
            "--api",
            "--",
            game,
        ]
        try:
            safety = _run_ludusavi(safety_args, timeout=BACKUP_TIMEOUT, low_priority=False)
        except subprocess.TimeoutExpired as e:
            raise SavesError("Safety backup timed out", 504) from e
        except OSError as e:
            raise SavesError(f"Safety backup failed: {e}", 500) from e

        if safety.returncode != 0:
            detail = _stderr_summary(safety.stderr) or f"Safety backup exited with status {safety.returncode}"
            raise SavesError(f"Safety backup failed: {detail}", 500)
        safety_data = _parse_api_json(safety.stdout)
        safety_err = _failed_games_message(safety_data)
        if safety_err:
            raise SavesError(f"Safety backup failed: {safety_err}", 500)

        restore_args = [
            "restore",
            "--force",
            "--no-cloud-sync",
            "--backup",
            backup_id,
            "--api",
            "--",
            game,
        ]
        try:
            restored = _run_ludusavi(restore_args, timeout=RESTORE_TIMEOUT, low_priority=False)
        except subprocess.TimeoutExpired as e:
            raise SavesError("Restore timed out", 504) from e
        except OSError as e:
            raise SavesError(f"Restore failed: {e}", 500) from e

        if restored.returncode != 0:
            detail = _stderr_summary(restored.stderr) or f"Restore exited with status {restored.returncode}"
            raise SavesError(f"Restore failed: {detail}", 500)
        restore_data = _parse_api_json(restored.stdout)
        restore_err = _failed_games_message(restore_data)
        if restore_err:
            raise SavesError(f"Restore failed: {restore_err}", 500)

        games_count, size = _extract_overall(restore_data)
        return {
            "status": "ok",
            "game": game,
            "backup_id": backup_id,
            "games": games_count,
            "bytes": size,
        }
    finally:
        with _lock:
            _restoring = False
        _invalidate_cache()
