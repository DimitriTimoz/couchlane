#!/usr/bin/env bash
# Build the SDL library of the native client for Macs with Apple silicon.
# Usage: build_sdl_macos.sh DIRECTORY
#
# macOS has no driver for many wired Xbox controllers. The SDL 2 shipped with the client
# cannot see them. SDL 3 can: it talks to them over USB with libusb. sdl2-compat offers the
# interface of SDL 2 on top of SDL 3, so the client works unchanged, rumble included.
set -euo pipefail

libusb=1.0.30
sdl3=3.4.22
compat=2.32.76
output=${1:?Usage: $0 DIRECTORY}
export MACOSX_DEPLOYMENT_TARGET=13.0

helper=$(cd "$(dirname "$0")/../desktop-client/helper" && pwd)
mkdir -p "$output"
output=$(cd "$output" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"

fetch() { # URL, checksum
    curl -fsSL --retry 3 --connect-timeout 10 -o archive "$1"
    printf '%s  archive\n' "$2" | shasum -a 256 -c - >/dev/null
    tar -xf archive
}
github=https://github.com
fetch "$github/libusb/libusb/releases/download/v$libusb/libusb-$libusb.tar.bz2" \
    fea36f34f9156400209595e300840767ab1a385ede1dc7ee893015aea9c6dbaf
fetch "$github/libsdl-org/SDL/releases/download/release-$sdl3/SDL3-$sdl3.tar.gz" \
    60311d7eb782ba4db8dcf29c01c25e04071973a464a31dd96016dcdbe3ec9427
fetch "$github/libsdl-org/sdl2-compat/releases/download/release-$compat/sdl2-compat-$compat.tar.gz" \
    36494b2094f0db24abdc8881c00ac584dc2e2b610d32cb2ffcd6aeac61eea936

build() { # source, options for cmake
    local source=$1
    shift
    if ! { cmake -S "$source" -B "$source/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64 \
        -DCMAKE_PREFIX_PATH="$work/prefix" "$@" && cmake --build "$source/build" --parallel; } >"$source.log" 2>&1; then
        tail -n 40 "$source.log"
        exit 1
    fi
}

echo "[sdl] Building libusb $libusb."
(cd "libusb-$libusb" && CFLAGS="-O2 -arch arm64" ./configure --quiet --host=aarch64-apple-darwin \
    --prefix="$work/prefix" --disable-shared --enable-static && make -s install) >libusb.log 2>&1 ||
    { tail -n 40 libusb.log; exit 1; }

echo "[sdl] Building SDL $sdl3."
# Controllers that another application holds come from the helper, see desktop-client/helper/.
cp "$helper/SDL_hidapi_steamxbox.h" "$helper/protocol.h" "SDL3-$sdl3/src/hidapi/"
[ "$(grep -c '^#ifdef SDL_JOYSTICK_HIDAPI_STEAMXBOX$' "SDL3-$sdl3/src/hidapi/SDL_hidapi.c")" = 2 ] || { echo "[sdl] SDL has changed." >&2; exit 1; }
sed -i '' 's/^#ifdef SDL_JOYSTICK_HIDAPI_STEAMXBOX$/#ifdef SDL_PLATFORM_MACOS/' "SDL3-$sdl3/src/hidapi/SDL_hidapi.c"
export PKG_CONFIG_LIBDIR="$work/prefix/lib/pkgconfig"
build "SDL3-$sdl3" -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_X11=OFF \
    -DSDL_HIDAPI_LIBUSB=ON -DSDL_HIDAPI_LIBUSB_SHARED=OFF \
    -DLibUSB_LIBRARY="$work/prefix/lib/libusb-1.0.a" -DLibUSB_INCLUDE_PATH="$work/prefix/include/libusb-1.0" \
    -DCMAKE_SHARED_LINKER_FLAGS="-framework Security"

echo "[sdl] Building sdl2-compat $compat."
build "sdl2-compat-$compat" -DSDL3_DIR="$work/SDL3-$sdl3/build" -DSDL2COMPAT_TESTS=OFF \
    -DSDL2COMPAT_INSTALL=OFF -DSDL2COMPAT_X11=OFF

cp -L "SDL3-$sdl3/build/libSDL3.dylib" "$output/libSDL3.dylib"
cp -L "sdl2-compat-$compat/build/libSDL2-2.0.0.dylib" "$output/libSDL2-2.0.0.dylib"
install_name_tool -id @rpath/libSDL3.dylib "$output/libSDL3.dylib"
install_name_tool -id @rpath/libSDL2-2.0.0.dylib "$output/libSDL2-2.0.0.dylib"
codesign --force --sign - "$output/libSDL3.dylib" "$output/libSDL2-2.0.0.dylib" 2>/dev/null
for library in "$output"/libSDL3.dylib "$output"/libSDL2-2.0.0.dylib; do
    # A library from Homebrew would be missing on other computers.
    if otool -L "$library" | grep -E '/opt/homebrew|/usr/local|libusb'; then
        echo "[sdl] $library needs a library that is not part of macOS." >&2
        exit 1
    fi
done
grep -q couchlane-controller "$output/libSDL3.dylib" || { echo "[sdl] SDL was built without the helper." >&2; exit 1; }
[ "$(nm "$output/libSDL3.dylib" | grep -c ' _libusb_')" -gt 0 ] || { echo "[sdl] SDL was built without libusb." >&2; exit 1; }
{
    printf 'libusb %s, LGPL 2.1 (linked into libSDL3.dylib)\n\n' "$libusb"
    cat "libusb-$libusb/COPYING"
    printf '\n\nSDL %s\n\n' "$sdl3"
    cat "SDL3-$sdl3/LICENSE.txt"
    printf '\n\nsdl2-compat %s\n\n' "$compat"
    cat "sdl2-compat-$compat/LICENSE.txt"
} >"$output/SDL-LICENSES.txt"
echo "[sdl] Ready in $output."
