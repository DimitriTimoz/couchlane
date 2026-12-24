"""Find and stop every process that belongs to a session."""

import os
import signal

MARKER = "KYBER_SESSION_ID"
_known = {}  # Session: {pid: start time}


def _stat(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            # The name can contain spaces and parentheses.
            fields = f.read().rpartition(")")[2].split()
        return fields[0], int(fields[1]), int(fields[19])
    except (OSError, IndexError, ValueError):
        return None


def _marker(pid):
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            prefix = MARKER.encode() + b"="
            for entry in f.read().split(b"\0"):
                if entry.startswith(prefix):
                    return entry[len(prefix):].decode("ascii", "replace")
    except OSError:
        pass
    return None


def name(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def snapshot():
    """Map each live process to (parent, start time)."""
    table = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            info = _stat(entry)
            if info and info[0] not in "ZX":
                table[int(entry)] = info[1:]
    return table


def track(session_id, pid):
    """Remember the first process of a session."""
    info = _stat(pid)
    if info:
        _known.setdefault(session_id, {})[pid] = info[2]


def tree(roots):
    """These processes and everything they started."""
    table = snapshot()
    return _descend(table, set(roots) & set(table))


def _descend(table, found):
    changed = True
    while changed:
        changed = False
        for pid, (parent, _) in table.items():
            if parent in found and pid not in found:
                found.add(pid)
                changed = True
    return found


def members(session_id):
    """Processes started by a session. The environment marker finds the ones that were
    detached from their parent, and ancestry finds the ones that cleared their environment.
    Chrome clears its own after a while, so processes that were found once are remembered."""
    table = snapshot()
    own = os.getpid()
    known = _known.get(session_id, {})
    found = {pid for pid, (_, started) in table.items()
             if pid != own and (known.get(pid) == started or _marker(pid) == session_id)}
    _descend(table, found)
    _known[session_id] = {pid: table[pid][1] for pid in found}
    if not found:
        del _known[session_id]
    return found


def send(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def terminate(pids):
    send(pids, signal.SIGTERM)


def kill(pids):
    send(pids, signal.SIGKILL)


def freeze(pids):
    send(pids, signal.SIGSTOP)


def thaw(pids):
    send(pids, signal.SIGCONT)


def reap():
    """Collect exited children, including orphans adopted as a subreaper."""
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return
        if pid == 0:
            return


def become_subreaper():
    import ctypes
    ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)
