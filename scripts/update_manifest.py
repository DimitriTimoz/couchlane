#!/usr/bin/env python3
"""Write latest.json, which tells the desktop client where the packages of a release are.

    update_manifest.py VERSION ADDRESS FOLDER

ADDRESS is where the files of FOLDER are published. Each package needs its signature next to it."""

import json
import os
import sys

# The updater looks for its own kind of package first, then for the system alone.
PACKAGES = {
    ".app.tar.gz": ("darwin-aarch64", "darwin-x86_64"),
    ".AppImage": ("linux-x86_64-appimage", "linux-x86_64"),
    ".deb": ("linux-x86_64-deb",),
    ".rpm": ("linux-x86_64-rpm",),
    "-setup.exe": ("windows-x86_64-nsis", "windows-x86_64"),
    ".msi": ("windows-x86_64-msi",),
}


def manifest(version, address, folder):
    platforms = {}
    for ending, targets in PACKAGES.items():
        found = [name for name in os.listdir(folder) if name.endswith(ending)]
        if len(found) != 1:
            raise SystemExit(f"Expected one package {ending}, found {found}")
        with open(os.path.join(folder, found[0] + ".sig"), encoding="utf-8") as f:
            signature = f.read().strip()
        if not signature:
            raise SystemExit(f"{found[0]} is not signed")
        for target in targets:
            platforms[target] = {"signature": signature, "url": f"{address}/{found[0]}"}
    return {"version": version, "platforms": platforms}


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print(json.dumps(manifest(*sys.argv[1:]), indent=2))
