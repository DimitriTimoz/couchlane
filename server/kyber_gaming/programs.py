"""Find what has to be started in the folder of a game, for games that come from no store."""

import os
import re
import struct
import unicodedata

MAX_FILES = 60_000
MAX_DEPTH = 7
HEAD = 8 * 1024 * 1024

SETUP = re.compile(r"^(setup|install)(?![a-z])|(?<!un)(setup|install|installer)$|^setup|[-_ .](setup|installer)[-_ .]", re.I)
SIGNATURES = (b"Inno Setup", b"Nullsoft.NSIS", b"NullsoftInst", b"InstallShield", b"WixBundle", b"Wise Installation",
              b"I\0n\0n\0o\0 \0S\0e\0t\0u\0p", b"I\0n\0s\0t\0a\0l\0l\0S\0h\0i\0e\0l\0d")
SUPPORT = re.compile(
    r"^unins|uninstall|crash|report|redist|vcredist|vc_redist|dxsetup|dxwebsetup|dotnet|ndp\d|oalinst|physx|prereq|createdump|"
    r"helper|handler|subprocess|monitor|updater|patcher|benchmark|config|settings|editor|server|autorun|cleanup|"
    r"7z|unzip|python|ffmpeg|cef|webview|steamcmd|easyanticheat|battleye|diagnos", re.I)
SUPPORT_FOLDERS = re.compile(r"redist|directx|dotnet|prerequisites|commonredist|support|__installer|easyanticheat|battleye", re.I)
# Windows itself, inside a prefix.
SYSTEM = {"windows", "internet explorer", "windows media player", "windows nt", "common files", "microsoft", "package cache",
          "temp", "windowspowershell"}
START = re.compile(r"^(start|run|launch|play)", re.I)
NOISE = re.compile(
    r"\b(v?\d+(\.\d+)+\w*|v\d+|x64|x86|x86 64|amd64|win(dows)?(32|64)?|linux(32|64)?|64 ?bit|32 ?bit|setup|installer|install|portable|"
    r"gog|generic|release|build|final|full|universal|steamos|tar|\d{4,})\b", re.I)
ARCHIVES = (".zip", ".7z", ".rar", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".iso")


def plain(text):
    text = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def title(filename):
    """``setup_some_game_v1.2.3_(64bit).exe`` is probably ``Some Game``."""
    stem = filename
    for extension in (*ARCHIVES, ".exe", ".msi", ".sh", ".run", ".appimage", ".x86_64", ".x86"):
        if stem.lower().endswith(extension):
            stem = stem[:-len(extension)]
            break
    stem = re.sub(r"\.part\d+$", "", stem, flags=re.I)
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", stem)
    text = re.sub(r"[_+]", " ", text)
    text = re.sub(r"(?<!\d)-|-(?!\d)|(?<=[a-z])-(?=\d)", " ", text, flags=re.I)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    text = " ".join(NOISE.sub(" ", text).split()).strip(" -.")
    text = text or stem
    return text if any(c.isupper() for c in text) else text.title()


def _read(path, size):
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


def _is_elf_program(data):
    """An executable for this kind of processor, and not a library."""
    if data[:4] != b"\x7fELF" or len(data) < 64:
        return False
    wide = data[4] == 2
    kind, machine = struct.unpack_from("<HH", data, 16)
    if kind not in (2, 3) or machine not in (3, 62):
        return False
    if kind == 2:
        return True
    offset = struct.unpack_from("<Q" if wide else "<I", data, 32 if wide else 28)[0]
    size, count = struct.unpack_from("<HH", data, 54 if wide else 42)
    return any(data[at:at + 4] == b"\x03\0\0\0" for at in range(offset, offset + size * count, size or 1))


def kind(path):
    """``windows``, ``linux`` or None for something that cannot be started."""
    name = os.path.basename(path).lower()
    extension = os.path.splitext(name)[1]
    if extension == ".msi":
        return "windows"
    if extension == ".exe":
        return "windows" if _read(path, 2) == b"MZ" else None
    if extension == ".sh":
        return "linux" if _read(path, 2) == b"#!" else None
    if extension in ("", ".x86_64", ".x86", ".x64", ".appimage", ".bin", ".run", ".linux", ".amd64"):
        return "linux" if _is_elf_program(_read(path, 4096)) else None
    # A name such as ``Game-1.2`` has no real extension.
    if re.fullmatch(r"\.\d+", extension):
        return "linux" if _is_elf_program(_read(path, 4096)) else None
    return None


def is_installer(path):
    name = os.path.basename(path)
    stem, extension = os.path.splitext(name)
    if extension.lower() == ".msi" or SETUP.search(stem):
        return True
    if extension.lower() != ".exe":
        return False
    data = _read(path, HEAD)
    return any(signature in data for signature in SIGNATURES)


def shortcuts(root):
    """Programs that the shortcuts of an installed Windows game point to, in lower case."""
    found = set()
    for place in ("ProgramData/Microsoft/Windows/Start Menu", "users"):
        for folder, _, names in os.walk(os.path.join(root, place)):
            for name in names:
                if name.lower().endswith(".lnk") and not re.search(r"unins", name, re.I):
                    for path in re.findall(rb"[Cc]:\\([^\0]{1,300}?\.exe)", _read(os.path.join(folder, name), 65536), re.I):
                        found.add(path.decode("cp1252", "replace").replace("\\", "/").lower())
    return found


def _score(relative, size, what, wanted, linked):
    parts = relative.split("/")
    stem = os.path.splitext(parts[-1])[0]
    own, score = plain(stem), 0
    if wanted and own:
        if own == wanted:
            score += 50
        elif len(own) > 2 and (own in wanted or wanted in own):
            score += 25
    score -= 4 * (len(parts) - 1)
    score += min(10, size // (5 * 1024 * 1024))
    if what == "linux":
        score += 12
        if parts[-1].lower().endswith(".sh"):
            score += 15 if START.match(stem) and len(parts) < 4 else -15
    if SUPPORT.search(stem) and own != wanted:
        score -= 70
    if any(SUPPORT_FOLDERS.search(part) for part in parts[:-1]):
        score -= 40
    if relative.lower() in linked:
        score += 60
    return score


def find(root, name="", windows=False):
    """Programs below ``root``, the most likely one first: {path, kind, installer, likely}."""
    found, left, wanted = [], MAX_FILES, plain(name)
    linked = shortcuts(root) if windows else ()
    for folder, folders, names in os.walk(root):
        relative = os.path.relpath(folder, root)
        depth = 0 if relative == "." else relative.count(os.sep) + 1
        folders[:] = sorted(f for f in folders if not f.startswith(".") and not (windows and f.lower() in SYSTEM)
                            and not os.path.islink(os.path.join(folder, f))) if depth < MAX_DEPTH else []
        left -= len(names)
        if left < 0:
            break
        for file in names:
            path = os.path.join(folder, file)
            if os.path.islink(path) or file.startswith("."):
                continue
            what = kind(path)
            if not what or (windows and what != "windows"):
                continue
            inner = os.path.relpath(path, root)
            score = _score(inner, os.path.getsize(path), what, wanted, linked)
            installer = what == "windows" and (file.lower().endswith(".msi") or bool(SETUP.search(os.path.splitext(file)[0])))
            found.append((score, {"path": inner, "kind": what, "installer": installer, "likely": score > -30}))
    found.sort(key=lambda item: (item[1]["installer"], -item[0], item[1]["path"]))
    return [item for _, item in found]
