#!/usr/bin/env bash
# Download the native Kyber client that is shipped inside the desktop application.
# Usage: prepare_kyclient_sidecar.sh linux|macos|windows
set -euo pipefail

version=0.30.0
revision=14116218cafaf7ecce0fa9753c6ffe2fa5ca5f78
source=https://gitlab.com/kyber/apps/kyber-desktop
# Build jobs of the release tag. Kyber publishes no build for Intel Macs: the
# application opens a browser window there.
case "${1:-}" in
    linux)   job=19049118359; checksum=ce7ef911c89c1e2a1f7c4d4ed75bcfaf70abec74c45284e0eba9d3132a2e7613 ;;
    macos)   job=19049118364; checksum=6b1ddafcfbb535c06143279eb3458fa90872073136d63d8bf1708fd2ac1a7ae8 ;;
    windows) job=19049118360; checksum=e4c52153112537e2d1d46a17f97908fff9958526f5e971ff6455d5683c849572 ;;
    *) echo "Usage: $0 linux|macos|windows" >&2; exit 2 ;;
esac

cd "$(dirname "$0")/.."
target=desktop-client/src-tauri/binaries
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

unpack() { # archive, folder. Git for Windows has no unzip.
    if command -v unzip >/dev/null; then unzip -q "$1" -d "$2"; else (cd "$2" && 7z x -y -bso0 "$1"); fi
}
get() { curl -fsSL --retry 3 --connect-timeout 10 "$1" -o "$2"; }

echo "[sidecar] Downloading Kyber $version for $1."
get "https://gitlab.com/api/v4/projects/78062492/jobs/$job/artifacts" "$work/client.zip"
actual=$({ sha256sum "$work/client.zip" 2>/dev/null || shasum -a 256 "$work/client.zip"; } | cut -d' ' -f1)
if [ "$actual" != "$checksum" ]; then
    echo "[sidecar] The checksum of the download is wrong: $actual" >&2
    exit 1
fi

mkdir -p "$target" "$work/out"
case "$1" in
    linux)
        package="kyber-ubuntu-noble-x86_64-$version"
        unzip -q "$work/client.zip" "$package.tar.bz2" -d "$work"
        tar -xjf "$work/$package.tar.bz2" -C "$work" "$package/bin/kyclient" "$package/lib"
        runtime="$work/out/kyclient-runtime"
        mkdir -p "$runtime"
        cp -a "$work/$package/lib" "$runtime/"
        install -m 0755 "$work/$package/bin/kyclient" "$work/out/kyclient"
        # linuxdeploy scans the libraries of resources too. Relative search paths let it and
        # the installed client find the same files without changing the environment.
        # shellcheck disable=SC2016
        patchelf --set-rpath '$ORIGIN/kyclient-runtime/lib:$ORIGIN/kyclient-runtime/lib/x86_64-linux-gnu' "$work/out/kyclient"
        while IFS= read -r -d '' library; do
            relative=$(realpath --relative-to="$(dirname "$library")" "$runtime/lib")
            patchelf --add-rpath "\$ORIGIN/$relative:\$ORIGIN/$relative/x86_64-linux-gnu" "$library"
        done < <(find "$runtime/lib" -type f -name '*.so*' -print0)
        notices="$runtime"
        ;;
    macos)
        package="Kyber-Client-arm64-$version.app"
        unzip -q "$work/client.zip" "$package.zip" -d "$work"
        unzip -q "$work/$package.zip" -d "$work"
        mv "$work/$package" "$work/out/kyclient.app"
        rm -f "$work/out/kyclient.app/Contents/MacOS/"*.pem
        # Replaces SDL 2, which cannot see wired Xbox controllers on a Mac.
        frameworks="$work/out/kyclient.app/Contents/Frameworks"
        # The build takes minutes. SDL_CACHE names a folder that keeps its result.
        sdl=${SDL_CACHE:-$work/sdl}
        sdl=${sdl/#\~/$HOME}
        [ -s "$sdl/SDL-LICENSES.txt" ] || scripts/build_sdl_macos.sh "$sdl"
        cp "$sdl/libSDL3.dylib" "$sdl/libSDL2-2.0.0.dylib" "$frameworks/"
        cp "$sdl/SDL-LICENSES.txt" "$work/out/"
        # Takes controllers back from other applications. The client offers to install it.
        clang -Wall -Wextra -Werror -O2 -arch arm64 -mmacosx-version-min=13.0 -o "$work/out/couchlane-controller" \
            desktop-client/helper/controller.c -framework IOKit -framework CoreFoundation
        cp desktop-client/helper/install.sh "$work/out/install-controller.sh"
        notices="$work/out"
        ;;
    windows)
        package="kyber-windows-x86_64-$version"
        unpack "$work/client.zip" "$work"
        unpack "$work/$package.zip" "$work"
        client="$work/$package"
        # The archive also holds the Windows server, which is not needed here.
        rm -rf "$client/include" "$client"/*.bat "$client"/*.pem "$client"/*.toml "$client"/{ffmpeg,txproto,kyservice,kycontroller,kynputserver,kyavserver}.exe
        mv "$client" "$work/out/kyclient"
        notices="$work/out/kyclient"
        ;;
esac
get "$source/-/raw/$revision/COPYING.AGPLv3" "$notices/COPYING.AGPLv3"
cp desktop-client/KYCLIENT.md "$notices/"

rm -rf -- "$target"/kyclient "$target"/kyclient.app "$target"/kyclient.exe "$target"/kyclient-runtime
cp -R "$work/out/." "$target/"
echo "[sidecar] Ready in $target."
