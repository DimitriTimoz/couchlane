#!/usr/bin/env bash
# Install the Eglantine Switch emulator (https://github.com/Djihads80/Eglantine).
# The AppImage is unpacked at build time, because FUSE is not available in containers.
set -euo pipefail

version="${EGLANTINE_VERSION:?}"
checksum="${EGLANTINE_SHA256:?}"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

curl -fsSL --retry 3 -o "$work/eglantine.AppImage" \
    "https://github.com/Djihads80/Eglantine/releases/download/$version/eglantine_${version}_linux-x86_64.AppImage"
printf '%s  %s\n' "$checksum" "$work/eglantine.AppImage" | sha256sum -c -
chmod +x "$work/eglantine.AppImage"
(cd "$work" && ./eglantine.AppImage --appimage-extract >/dev/null)

rm -rf /opt/eglantine
mv "$work/squashfs-root" /opt/eglantine
chmod -R a+rX,u+w /opt/eglantine
printf '#!/bin/sh\nexec /opt/eglantine/AppRun "$@"\n' > /usr/local/bin/eglantine
chmod 755 /usr/local/bin/eglantine
