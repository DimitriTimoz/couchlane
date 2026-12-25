"""Whether somebody is connected to the stream."""

from . import config

ESTABLISHED = "01"
TABLES = ("/proc/net/tcp", "/proc/net/tcp6")


def count_in(text, port):
    """Established connections to a local port, from the format of /proc/net/tcp."""
    wanted, found = f"{port:04X}", 0
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) > 3 and fields[3] == ESTABLISHED and fields[1].rpartition(":")[2] == wanted:
            found += 1
    return found


def connected():
    """Every transport keeps a control connection in TCP. None when this cannot be known."""
    total = 0
    for path in TABLES:
        try:
            with open(path, encoding="ascii", errors="replace") as f:
                total += count_in(f.read(), config.STREAM_PORT)
        except OSError:
            if path == TABLES[0]:
                return None
    return total
