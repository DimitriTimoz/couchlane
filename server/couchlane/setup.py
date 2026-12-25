"""Prepare the container. Runs as root before the supervisor starts.

Every step is safe to repeat, because it runs on each start."""

import glob
import grp
import hashlib
import os
import pwd
import re
import shutil
import stat
import subprocess
import traceback

from . import config, credentials, gpu, launchers_setup, migrate, streamconf, tls

GAME_DIRS = (
    "steam/steamapps", "heroic/prefixes", "heroic/tools",
    "retroarch/cores", "retroarch/system", "retroarch/saves", "retroarch/states",
    "retroarch/config", "retroarch/playlists", "retroarch/thumbnails",
    "added", "downloads", "roms/eglantine/games", "roms/eglantine/updates", "roms/eglantine/dlc",
    "roms/eglantine/keys", "roms/eglantine/firmware", "roms/eglantine/mods",
    "roms/ps1", "roms/ps2", "roms/n64", "roms/snes", "roms/nes", "roms/gba",
    "roms/gb", "roms/nds", "roms/megadrive", "roms/mastersystem", "roms/pcengine", "roms/arcade", "roms/saves", "bios", "saves",
)


def step(name, func, *args, fatal=False):
    try:
        return func(*args)
    except SystemExit:
        raise
    except Exception:
        if fatal:
            raise
        print(f"[setup] WARNING: '{name}' failed, continuing without it.")
        traceback.print_exc()
        return None


def mount_type(path):
    """Filesystem type of the mount that contains ``path``."""
    best, fstype = "", ""
    with open("/proc/self/mountinfo", encoding="utf-8") as f:
        for line in f:
            left, _, right = line.partition(" - ")
            point = left.split()[4]
            if (path == point or path.startswith(point.rstrip("/") + "/")) and len(point) >= len(best):
                best, fstype = point, right.split()[0]
    return fstype


def is_private_device(path):
    """True for device nodes that belong to this container. Nodes bind-mounted from the
    host live on devtmpfs, and changing those would change the host itself."""
    return mount_type(path) == "tmpfs"


def allow_devices():
    """Give the gamer user access to GPUs and controllers through groups."""
    overflow = config.read_json("/proc/sys/kernel/overflowgid", 65534)
    nodes = glob.glob("/dev/dri/*") + glob.glob("/dev/input/*") + ["/dev/uinput", "/dev/uhid"]
    nodes += glob.glob("/dev/hidraw*") + glob.glob("/dev/nvidia*")
    groups = set()
    for node in nodes:
        try:
            info = os.stat(node)
        except OSError:
            continue
        if not stat.S_ISCHR(info.st_mode) or info.st_mode & 0o006 == 0o006:
            continue
        gid = info.st_gid
        if gid in (0, overflow) or not info.st_mode & stat.S_IWGRP:
            if not is_private_device(node):
                print(f"[setup] WARNING: {node} is not accessible, and it belongs to the host. "
                      "Give it a group with read and write access on the host.")
                continue
            gid = grp.getgrnam("render" if node.startswith("/dev/dri") else "input").gr_gid
            os.chown(node, info.st_uid, gid)
            os.chmod(node, 0o660)
        groups.add(gid)
    for gid in groups:
        try:
            name = grp.getgrgid(gid).gr_name
        except KeyError:
            name = f"host-{gid}"
            subprocess.run(["groupadd", "--gid", str(gid), name], check=True)
        subprocess.run(["usermod", "-aG", name, config.GAMER], check=True)


def hide_unselected_gpus(report):
    """The Kyber encoder always opens the first render node, so leave only the chosen one."""
    selected = (report.get("gpu") or {}).get("render_node")
    if not selected or report["encoder"] != "vaapi":
        return
    for other in report["available"]:
        node = other.get("render_node")
        if node and node != selected:
            if is_private_device(node):
                os.unlink(node)
            elif node < selected:
                print(f"[setup] WARNING: the encoder will use {node} instead of {selected}. "
                      "Pass only the GPU you want to the container.")


def sync_desktop_config(owner):
    """Install the shipped Openbox and Tint2 files, but keep files the user edited."""
    manifest_path = os.path.join(config.HOME, ".config/kyber/synced.json")
    manifest = config.read_json(manifest_path, {}) or {}
    sources = {
        os.path.join(config.ETC_DIR, "openbox"): ".config/openbox",
        os.path.join(config.ETC_DIR, "tint2"): ".config/tint2",
        "/usr/share/themes/CouchlaneDark": ".themes/CouchlaneDark",
    }

    def digest(path):
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    for source, relative in sources.items():
        for root, _, files in os.walk(source):
            for name in files:
                src = os.path.join(root, name)
                rel = os.path.normpath(os.path.join(relative, os.path.relpath(src, source)))
                dst = os.path.join(config.HOME, rel)
                new = digest(src)
                if os.path.exists(dst):
                    current = digest(dst)
                    if current == new:
                        manifest[rel] = new
                        continue
                    if rel in manifest and manifest[rel] != current:
                        print(f"[setup] Keeping your changes in {dst}.")
                        continue
                with open(src, "rb") as f:
                    mode = 0o755 if os.access(src, os.X_OK) else 0o644
                    config.write_atomic(dst, f.read(), mode, owner)
                manifest[rel] = new
    config.write_json(manifest_path, manifest, 0o644, owner)
    # Older images copied the audio configuration into the home volume. It now lives in
    # /etc, and loading it twice would create two audio outputs.
    for name in ("10-virtual-sink.conf", "20-clock.conf"):
        old = os.path.join(config.HOME, ".config/pipewire/pipewire.conf.d", name)
        new = os.path.join("/etc/pipewire/pipewire.conf.d", name)
        if os.path.isfile(old) and os.path.isfile(new) and digest(old) == digest(new):
            os.unlink(old)


def fix_ownership(owner):
    """Give files to the gamer user. A full pass runs only when PUID or PGID changed."""
    marker = os.path.join(config.HOME, ".config/kyber/owner")
    wanted = f"{owner[0]}:{owner[1]}"
    try:
        with open(marker, encoding="utf-8") as f:
            previous = f.read().strip()
    except OSError:
        previous = None
    not_ours = ["(", "!", "-uid", str(owner[0]), "-o", "!", "-gid", str(owner[1]), ")"]
    give = ["-exec", "chown", "-h", wanted, "{}", "+"]
    if previous == wanted:
        subprocess.run(["find", config.HOME, "-xdev", "-maxdepth", "4", *not_ours, *give], check=False)
        subprocess.run(["find", config.GAMES_DIR, "-maxdepth", "3", *not_ours, *give], check=False)
        return
    subprocess.run(["find", config.HOME, "-xdev", *not_ours, *give], check=False)
    subprocess.run(["find", config.GAMES_DIR, "-maxdepth", "3", *not_ours, *give], check=False)
    if previous:
        # Large libraries can take minutes: do not delay the start for them.
        print("[setup] PUID or PGID changed, updating the owner of the games in the background.")
        subprocess.Popen(["find", config.GAMES_DIR, *not_ours, *give], start_new_session=True)
    config.write_atomic(marker, wanted + "\n", 0o644, owner)


def create_directories(owner):
    os.makedirs(config.GAMES_DIR, exist_ok=True)
    for name in GAME_DIRS:
        path = os.path.join(config.GAMES_DIR, name)
        if not os.path.isdir(path):
            os.makedirs(path)
    for name in (".config", ".local/share", ".cache", ".steam/debian-installation", ".local/share/Steam"):
        os.makedirs(os.path.join(config.HOME, name), exist_ok=True)


def link_game_data():
    home, games = config.HOME, config.GAMES_DIR
    moves = {
        "roms": "roms",
        "bios": "bios",
        "saves": "saves",
        ".local/share/Steam/steamapps": "steam/steamapps",
        ".steam/debian-installation/steamapps": "steam/steamapps",
        ".config/retroarch": "retroarch/config",
    }
    for src, dst in moves.items():
        step(f"move {src}", migrate.migrate_and_link, os.path.join(home, src), os.path.join(games, dst), games)
    migrate.link(os.path.join(games, "heroic"), os.path.join(games, "Heroic"))
    migrate.link(games, os.path.join(home, "Games"))
    step("move Heroic tools", migrate.migrate_and_link,
         os.path.join(home, ".config/heroic/tools"), os.path.join(games, "heroic/tools"), games)
    # Some AppImages have this path built in.
    if not os.path.lexists("/home/user"):
        os.symlink(home, "/home/user")
    shutil.rmtree(os.path.join(home, ".kyber_uploads"), ignore_errors=True)


def install_nvidia(report_gpus):
    if report_gpus:
        res = subprocess.run(["/usr/local/bin/install_nvidia_xorg.sh"], check=False)
        if res.returncode != 0:
            print("[setup] WARNING: the NVIDIA display driver could not be installed. "
                  "Games will not be accelerated until this is fixed.")


def write_xauthority(owner):
    """Only processes of the gamer user can use the display."""
    cookie = os.urandom(16).hex()
    if os.path.lexists(config.XAUTHORITY):
        os.unlink(config.XAUTHORITY)
    subprocess.run(["xauth", "-q", "-f", config.XAUTHORITY, "add", config.DISPLAY, ".", cookie],
                   check=True, capture_output=True)
    os.chmod(config.XAUTHORITY, 0o600)
    os.chown(config.XAUTHORITY, *owner)


def main():
    account = pwd.getpwnam(config.GAMER)
    owner = (account.pw_uid, account.pw_gid)
    print(f"[setup] Couchlane {config.version()}")

    os.makedirs(config.RUN_DIR, exist_ok=True)
    os.chown(config.RUN_DIR, *owner)
    os.chmod(config.RUN_DIR, 0o700)
    for path in (config.DISPLAY_FILE, config.SESSION_SOCKET):
        if os.path.lexists(path):
            os.unlink(path)

    step("create directories", create_directories, owner, fatal=True)
    step("move game data", link_game_data)
    step("desktop configuration", sync_desktop_config, owner)
    step("profile locks", launchers_setup.clean_profile_locks)
    step("Steam configuration", launchers_setup.configure_steam, owner)
    launchers_setup.clean_steam_locks()
    step("Heroic configuration", launchers_setup.configure_heroic, owner)
    step("RetroArch configuration", launchers_setup.configure_retroarch, owner)
    step("Switch emulator configuration", launchers_setup.configure_switch, owner)
    creds = step("credentials", credentials.resolve, owner, fatal=True)
    config.write_json(config.CREDENTIALS_FILE, creds, 0o600, owner)
    step("file ownership", fix_ownership, owner)
    step("TLS certificate", tls.ensure_certificate, owner, fatal=True)
    step("display access", write_xauthority, owner, fatal=True)

    step("device access", allow_devices)
    step("NVIDIA driver", lambda: install_nvidia(gpu.list_nvidia_gpus()))
    report = step("GPU detection", gpu.detect) or {
        "gpu": None, "available": [], "encoder": "x264", "encoder_env": {},
        "encoder_note": "GPU detection failed", "grab_backend": "xcb",
        "display_candidates": ["dummy"],
    }
    step("GPU selection", hide_unselected_gpus, report)
    config.write_json(config.GPU_FILE, report, 0o644, owner)
    chosen = report["gpu"]
    label = "none, everything is rendered by the CPU" if not chosen else " ".join(
        str(chosen.get(k)) for k in ("vendor", "name", "pci") if chosen.get(k))
    print(f"[setup] GPU: {label}")
    print(f"[setup] Video encoder: {report['encoder']} ({report['encoder_note']})")
    print(f"[setup] Display: {', then '.join(report['display_candidates'])}")

    with open(os.path.join(config.ETC_DIR, "kyber_config.toml"), encoding="utf-8") as f:
        text = streamconf.render(f.read(), creds, report, config.env_flag("COUCHLANE_BASIC_AUTH", True))
    config.write_atomic(os.path.join(config.RUN_DIR, "kyber_config.toml"), text, 0o600, owner)

    print(f"[setup] Login user: {creds['user']}")
    if creds["generated"]:
        print("[setup] ==================================================================")
        print("[setup] No AUTH_PASSWORD was set (or it was a known default).")
        print(f"[setup] Use this password to sign in: {creds['password']}")
        print("[setup] Set AUTH_PASSWORD to choose your own.")
        print("[setup] ==================================================================")
