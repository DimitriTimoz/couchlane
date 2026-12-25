#!/usr/bin/env bash
# Start an image without a GPU and test it from the inside.
# Usage: tests/container/run.sh IMAGE [more options for docker run]
set -euo pipefail

image=${1:?Usage: $0 IMAGE [docker run options]}
shift
here=$(cd "$(dirname "$0")" && pwd)
name=couchlane-test-$$
password=container-test-password

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        docker logs "$name" 2>&1 | tail -n 40 || true
        docker exec "$name" sh -c 'tail -n 40 /var/log/supervisor/session.log /var/log/supervisor/control.log /var/log/supervisor/kyber.log' || true
    fi
    docker rm -fv "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

wait_healthy() {
    for _ in $(seq 90); do
        if docker exec "$name" curl -kfsS -o /dev/null https://127.0.0.1:8081/api/health 2>/dev/null; then
            return
        fi
        sleep 2
    done
    echo "The container is not healthy." >&2
    return 1
}

check() {
    docker exec -u gamer -e DISPLAY=:20 -e XAUTHORITY=/home/gamer/.Xauthority "$name" \
        python3 /opt/kyber-tests/check.py "$password" "$@"
}

# The same permissions and network as docker-compose.yml. udev announces controllers on the network
# of the host. PRIVILEGED=1 tests with all of them.
permissions=(--security-opt seccomp=unconfined --security-opt apparmor=unconfined --security-opt systempaths=unconfined
    --cap-add SYS_NICE --device /dev/uinput --device-cgroup-rule "c 13:* rmw")
[ -z "${PRIVILEGED:-}" ] || permissions=(--privileged)

docker run -d --name "$name" --platform linux/amd64 "${permissions[@]}" --shm-size 1g --network host \
    -v /dev/input:/dev/input -v /run/udev:/run/udev:ro \
    -e AUTH_PASSWORD="$password" -e PUID=1234 -e PGID=1235 \
    -v "$here:/opt/kyber-tests:ro" -v "$here/launchers.json:/etc/kyber/launchers.json:ro" \
    "$@" "$image" >/dev/null
wait_healthy
check
echo "Restarting the container."
docker restart -t 20 "$name" >/dev/null
wait_healthy
# What depends on the start of the container. The rest was just tested.
check logins hub_is_shown launch_resume_and_stop controller_returns_to_the_hub keyboard_and_mouse microphone saves real_applications
