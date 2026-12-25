#!/usr/bin/env bash
# Start the Kyber stream server once the display is ready.
set -euo pipefail

export PATH="/opt/kyber/bin:$PATH"
export LD_LIBRARY_PATH="/opt/kyber/lib:/opt/kyber/lib/x86_64-linux-gnu:/opt/kyber/lib64"
export KYBER_CONFIG=/run/kyber/kyber_config.toml
# Written by the control API and the session manager, see guests.py.
export KYBER_INVITATION_FILE=/run/kyber/invitation KYBER_GUEST_PLAY_FILE=/run/kyber/guest-play

until [ -s /run/kyber/display.json ] && xdpyinfo >/dev/null 2>&1; do sleep 0.5; done
until pactl info >/dev/null 2>&1; do sleep 0.5; done

# Driver selection found by 'kyber-gaming setup', for example LIBVA_DRIVER_NAME.
while IFS= read -r assignment; do
    export "${assignment?}"
done < <(python3 -c '
import json
for name, value in json.load(open("/run/kyber/gpu.json")).get("encoder_env", {}).items():
    print(f"{name}={value}")')

cd /run/kyber
exec kycontroller "$@"
