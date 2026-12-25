#!/usr/bin/env bash
# Prepare the container as root, then hand over to the process supervisor.
set -euo pipefail

export PUID="${PUID:-1000}" PGID="${PGID:-1000}"
if ! [[ $PUID =~ ^[1-9][0-9]*$ && $PGID =~ ^[1-9][0-9]*$ ]]; then
    echo "[entrypoint] PUID and PGID must be numbers greater than zero." >&2
    exit 1
fi

if [ "$(id -u gamer)" != "$PUID" ] || [ "$(id -g gamer)" != "$PGID" ]; then
    groupmod -o -g "$PGID" gamer
    usermod -o -u "$PUID" -g "$PGID" gamer 2>/dev/null
fi

export XDG_RUNTIME_DIR="/run/user/$PUID"
export PULSE_SERVER="${PULSE_SERVER:-unix:$XDG_RUNTIME_DIR/pulse/native}"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
# The container shares the network of the host, where a desktop may already use :0.
export DISPLAY="${DISPLAY_NUM:-:20}" XAUTHORITY=/home/gamer/.Xauthority
export PYTHONPATH=/opt/kyber/server PYTHONUNBUFFERED=1
mkdir -p "$XDG_RUNTIME_DIR" /run/dbus /var/log/supervisor
# Sockets and lock files from a previous run would stop the services from starting.
find "$XDG_RUNTIME_DIR" -xdev -mindepth 1 -delete 2>/dev/null || true
rm -f /run/dbus/pid
chown gamer:gamer "$XDG_RUNTIME_DIR" /home/gamer
chmod 0700 "$XDG_RUNTIME_DIR"

python3 -m kyber_gaming setup

# Some games crash each time they close. A dump of their memory fills the disk by 1 GB each time.
ulimit -c 0

# Games and launchers must not inherit the password.
unset AUTH_PASSWORD
exec /usr/bin/supervisord -c /etc/supervisor/conf.d/supervisord.conf
