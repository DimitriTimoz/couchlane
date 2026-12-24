"""The list of launchers shown in the hub (config/launchers.json)."""

import os
import re
import shlex
import shutil

from . import config, library

BUILTIN = {"desktop", "rom-manager"}
SEARCH_PATH = "/usr/games:/usr/local/games:/opt/Heroic:/usr/local/bin:/usr/bin:/bin"
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def parse_command(command):
    try:
        return shlex.split(command or "")
    except ValueError:
        return []


def load():
    data = config.read_json(config.LAUNCHERS_FILE)
    if not isinstance(data, dict):
        print(f"[launchers] {config.LAUNCHERS_FILE} is missing or is not valid JSON.")
        data = {}
    items = []
    for item in data.get("items", []):
        if not isinstance(item, dict) or not ID.fullmatch(str(item.get("id", ""))):
            print(f"[launchers] Ignoring an entry without a valid id: {item!r:.80}")
            continue
        argv = parse_command(item.get("command"))
        item = {**item, "name": item.get("name") or item["id"]}
        item["installed"] = item["id"] in BUILTIN or bool(argv and shutil.which(argv[0], path=SEARCH_PATH))
        items.append(item)
    used = {i.get("category") for i in items}
    categories = [c for c in data.get("categories", []) if isinstance(c, dict)
                  and (c.get("id") == "all" or c.get("id") in used)]
    return {"categories": categories or [{"id": "all", "name": "All"}], "items": items}


def command(launcher_id):
    """Command line of a launcher or of an installed game, or None when it is unknown or not installed."""
    for item in load()["items"]:
        if item["id"] == launcher_id:
            argv = parse_command(item.get("command"))
            binary = shutil.which(argv[0], path=SEARCH_PATH) if argv else None
            return [os.path.abspath(binary), *argv[1:]] if binary else None
    return library.command(launcher_id)
