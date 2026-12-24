"""Install the Steam client files before the first start.

The Debian launcher would otherwise ask for confirmation in a dialog that cannot be
reached with a controller. Version and checksum are the ones of that launcher."""

import hashlib
import io
import os
import re
import shutil
import sys
import tarfile
import urllib.request

from . import config

LAUNCHER = "/usr/games/steam"
BOOTSTRAP = "steam-launcher/bootstraplinux_ubuntu12_32.tar.xz"


def launcher_release():
    with open(LAUNCHER, encoding="utf-8", errors="replace") as f:
        text = f.read()
    version = re.search(r'^version="([\d.]+)"', text, re.M)
    digest = re.search(r'^sha256="([0-9a-f]{64})"', text, re.M)
    return (version[1], digest[1]) if version and digest else None


def install():
    root = os.path.join(config.HOME, ".steam/debian-installation")
    if os.path.exists(os.path.join(root, "steam.sh")):
        return
    release = launcher_release()
    if not release:
        return
    version, digest = release
    url = f"https://repo.steampowered.com/steam/archive/beta/steam_{version}.tar.gz"
    print(f"Downloading the Steam client {version}...", flush=True)
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read(200_000_000)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("the downloaded Steam client does not match its checksum")
    cache = os.path.join(root, "deb-installer")
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, f"steam_{version}.tar.gz"), "wb") as f:
        f.write(data)
    with tarfile.open(fileobj=io.BytesIO(data)) as outer:
        inner = outer.extractfile(BOOTSTRAP).read()
    launcher_dir = os.path.join(cache, "steam-launcher")
    os.makedirs(launcher_dir, exist_ok=True)
    with open(os.path.join(cache, BOOTSTRAP), "wb") as f:
        f.write(inner)
    with tarfile.open(fileobj=io.BytesIO(inner)) as archive:
        archive.extractall(root, filter="tar")
    with open(os.path.join(cache, "version"), "w", encoding="ascii") as f:
        f.write(version + "\n")


def run(argv):
    try:
        install()
    except Exception as e:
        # The launcher can still do it, after asking.
        print(f"Preparing Steam failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    binary = shutil.which(argv[0]) or argv[0]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    os.execve(binary, argv, env)
