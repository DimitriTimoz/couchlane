#!/usr/bin/env bash
# ==============================================================================
# Kyber Gaming - Adaptive Multiarch NVIDIA Xorg, GLX, Vulkan & NvFBC Installer
#
# Detects the exact host NVIDIA driver version, validates ABI compatibility,
# and automatically installs both 64-bit and 32-bit userspace acceleration
# libraries (libglxserver_nvidia, NvFBC, 32-bit GLX/Vulkan runtimes).
# Automatically self-heals when host drivers are upgraded.
# ==============================================================================
set -euo pipefail

LOG_PREFIX="[nvidia-driver]"
if [ -n "${NVIDIA_DRIVER_CACHE:-}" ]; then
    CACHE_DIR="$NVIDIA_DRIVER_CACHE"
elif [ -d /var/cache/nvidia-driver ] && grep -q "/var/cache/nvidia-driver" /proc/mounts 2>/dev/null; then
    CACHE_DIR="/var/cache/nvidia-driver"
else
    CACHE_DIR="/home/gamer/.cache/nvidia-driver"
fi
XORG_EXT_DIR="/usr/lib/xorg/modules/extensions"
LIB64_DIR="/usr/lib/x86_64-linux-gnu"
LIB32_DIR="/usr/lib/i386-linux-gnu"

XORG_DRV="/usr/lib/xorg/modules/drivers/nvidia_drv.so"
if [ "$(uname -m)" != x86_64 ]; then
    echo "$LOG_PREFIX Only x86_64 hosts are supported."
    exit 1
fi

# 1. A file mounted by the NVIDIA Container Toolkit always matches the host. A copy
# installed by this script records its version, so it can be replaced after an upgrade.
is_mounted() { grep -qF " $1 " /proc/self/mountinfo; }

# 2. Detect exact host kernel driver version
VER=""
if [ -r /proc/driver/nvidia/version ]; then
    VER=$(sed -n 's/.*Kernel Module[[:space:]]*\([0-9][0-9.]*\).*/\1/p' /proc/driver/nvidia/version | head -n 1)
fi
# The open kernel module writes "NVIDIA UNIX Open Kernel Module for x86_64  VERSION".
if [ -z "$VER" ] && [ -r /proc/driver/nvidia/version ]; then
    VER=$(sed -n 's/^NVRM.*x86_64[[:space:]]*\([0-9][0-9.]*\).*/\1/p' /proc/driver/nvidia/version | head -n 1)
fi
if [ -z "$VER" ] && command -v nvidia-smi >/dev/null 2>&1; then
    VER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -n 1 | tr -d '[:space:]')
fi
if [ -z "$VER" ]; then
    echo "$LOG_PREFIX ERROR: Unable to detect host NVIDIA driver version from /proc or nvidia-smi."
    exit 1
fi

echo "$LOG_PREFIX Detected host NVIDIA driver version: $VER"

# 3. Check existing installed versions to detect driver upgrades
need_install=false

if [ ! -f "$XORG_DRV" ] || { ! is_mounted "$XORG_DRV" && [ "$(cat "$XORG_DRV.version" 2>/dev/null)" != "$VER" ]; }; then
    echo "$LOG_PREFIX The Xorg driver for $VER is missing."
    need_install=true
fi

CURRENT_GLX_TARGET=$(readlink "$XORG_EXT_DIR/libglxserver_nvidia.so" 2>/dev/null || true)
if [ "$CURRENT_GLX_TARGET" != "libglxserver_nvidia.so.$VER" ] || [ ! -f "$XORG_EXT_DIR/libglxserver_nvidia.so.$VER" ]; then
    echo "$LOG_PREFIX GLX server module mismatch or missing (found: '$CURRENT_GLX_TARGET', required: 'libglxserver_nvidia.so.$VER')."
    need_install=true
fi

if [ ! -f "$LIB64_DIR/libnvidia-fbc.so.$VER" ]; then
    echo "$LOG_PREFIX 64-bit libnvidia-fbc.so.$VER missing."
    need_install=true
fi

if [ ! -f "$LIB32_DIR/libGLX_nvidia.so.$VER" ] || [ ! -f "$LIB32_DIR/libnvidia-glcore.so.$VER" ]; then
    echo "$LOG_PREFIX 32-bit OpenGL / Vulkan runtime libraries missing for version $VER."
    need_install=true
fi

if ! $need_install; then
    echo "$LOG_PREFIX All 64-bit and 32-bit NVIDIA userspace libraries match host driver $VER."
    exit 0
fi

echo "$LOG_PREFIX Host driver upgrade or missing components detected. Installing userspace libraries for $VER..."

# 4. Acquire installer archive (cached across restarts via persistent volume)
RUN_FILE="$CACHE_DIR/NVIDIA-Linux-x86_64-$VER.run"
mkdir -p "$CACHE_DIR" "$XORG_EXT_DIR" "$LIB64_DIR" "$LIB32_DIR"

# The archive carries its own checksums. "--check" fails for a truncated download.
if ! { [ -s "$RUN_FILE" ] && sh "$RUN_FILE" --check >/dev/null 2>&1; }; then
    rm -f "$RUN_FILE"
    for host in download.nvidia.com us.download.nvidia.com; do
        for path in XFree86/Linux-x86_64 tesla; do
            [ -s "$RUN_FILE" ] && break 2
            echo "$LOG_PREFIX Downloading the NVIDIA installer from $host/$path..."
            if curl -fsSL --retry 2 --connect-timeout 20 --speed-limit 10000 --speed-time 60 \
                -o "$RUN_FILE.part" "https://$host/$path/$VER/NVIDIA-Linux-x86_64-$VER.run" &&
                sh "$RUN_FILE.part" --check >/dev/null 2>&1; then
                mv "$RUN_FILE.part" "$RUN_FILE"
            else
                rm -f "$RUN_FILE.part"
            fi
        done
    done
    if [ ! -s "$RUN_FILE" ]; then
        echo "$LOG_PREFIX ERROR: the NVIDIA installer for $VER could not be downloaded."
        exit 1
    fi
fi
# Installers of previous driver versions are several hundred megabytes each.
find "$CACHE_DIR" -maxdepth 1 -name 'NVIDIA-Linux-x86_64-*.run' ! -path "$RUN_FILE" -delete

# Remove older copies only now that the new ones are available.
for old in "$XORG_EXT_DIR"/libglxserver_nvidia.so* "$LIB64_DIR"/libnvidia-fbc.so.* \
    "$LIB32_DIR"/libnvidia* "$LIB32_DIR"/libGLX_nvidia*; do
    if [ -e "$old" ] || [ -L "$old" ]; then
        is_mounted "$old" || rm -f "$old"
    fi
done

# 5. Extract userspace files (target directory must not exist prior to extraction)
EXTRACT_DIR="/tmp/nvidia-$VER"
rm -rf "$EXTRACT_DIR"
echo "$LOG_PREFIX Extracting userspace binaries from installer..."
sh "$RUN_FILE" --extract-only --target "$EXTRACT_DIR" >/dev/null

if ! is_mounted "$XORG_DRV"; then
    install -D -m 0755 "$EXTRACT_DIR/nvidia_drv.so" "$XORG_DRV"
    echo "$VER" > "$XORG_DRV.version"
fi

# 6. Install 64-bit Xorg & GLX acceleration modules
echo "$LOG_PREFIX Installing 64-bit acceleration libraries..."
# The links are always written: the files can be mounted while the links were removed above.
if ! is_mounted "$XORG_EXT_DIR/libglxserver_nvidia.so.$VER"; then
    install -m 0755 "$EXTRACT_DIR/libglxserver_nvidia.so.$VER" "$XORG_EXT_DIR/libglxserver_nvidia.so.$VER"
fi
ln -sf "libglxserver_nvidia.so.$VER" "$XORG_EXT_DIR/libglxserver_nvidia.so"

# Install NvFBC (64-bit)
if ! is_mounted "$LIB64_DIR/libnvidia-fbc.so.$VER"; then
    install -m 0755 "$EXTRACT_DIR/libnvidia-fbc.so.$VER" "$LIB64_DIR/"
fi
ln -sf "libnvidia-fbc.so.$VER" "$LIB64_DIR/libnvidia-fbc.so.1"
ln -sf "libnvidia-fbc.so.1" "$LIB64_DIR/libnvidia-fbc.so"

# Install other 64-bit components only if not already bind-mounted by Container Toolkit
for lib in libnvidia-glcore libnvidia-gpucomp libnvidia-glvkspirv libnvidia-glsi libnvidia-eglcore; do
    if [ -f "$EXTRACT_DIR/$lib.so.$VER" ] && [ ! -f "$LIB64_DIR/$lib.so.$VER" ]; then
        install -m 0755 "$EXTRACT_DIR/$lib.so.$VER" "$LIB64_DIR/" || true
    fi
done

# 7. Install 32-bit acceleration libraries (essential for Steam, Wine, Proton 32-bit DirectX games)
if [ -d "$EXTRACT_DIR/32" ]; then
    echo "$LOG_PREFIX Installing 32-bit OpenGL / Vulkan / CUDA runtime libraries..."
    # The archive also holds the vendor-neutral libraries, which must stay those of Ubuntu.
    for lib32 in "$EXTRACT_DIR/32"/*.so."$VER"; do
        if [ -f "$lib32" ]; then
            install -m 0755 "$lib32" "$LIB32_DIR/" || true
        fi
    done

    # 32-bit GLX symlinks
    if [ -f "$LIB32_DIR/libGLX_nvidia.so.$VER" ]; then
        ln -sf "libGLX_nvidia.so.$VER" "$LIB32_DIR/libGLX_nvidia.so.0"
        ln -sf "libGLX_nvidia.so.0" "$LIB32_DIR/libGLX_nvidia.so"
    fi

    # 32-bit EGL symlinks
    if [ -f "$LIB32_DIR/libEGL_nvidia.so.$VER" ]; then
        ln -sf "libEGL_nvidia.so.$VER" "$LIB32_DIR/libEGL_nvidia.so.0"
    fi

    # 32-bit GLESv2 symlinks
    if [ -f "$LIB32_DIR/libGLESv2_nvidia.so.$VER" ]; then
        ln -sf "libGLESv2_nvidia.so.$VER" "$LIB32_DIR/libGLESv2_nvidia.so.2"
    fi

    # 32-bit CUDA symlinks
    if [ -f "$LIB32_DIR/libcuda.so.$VER" ]; then
        ln -sf "libcuda.so.$VER" "$LIB32_DIR/libcuda.so.1"
        ln -sf "libcuda.so.1" "$LIB32_DIR/libcuda.so"
    fi

    # 32-bit NvFBC symlinks
    if [ -f "$LIB32_DIR/libnvidia-fbc.so.$VER" ]; then
        ln -sf "libnvidia-fbc.so.$VER" "$LIB32_DIR/libnvidia-fbc.so.1"
        ln -sf "libnvidia-fbc.so.1" "$LIB32_DIR/libnvidia-fbc.so"
    fi

    # 32-bit Encode symlinks
    if [ -f "$LIB32_DIR/libnvidia-encode.so.$VER" ]; then
        ln -sf "libnvidia-encode.so.$VER" "$LIB32_DIR/libnvidia-encode.so.1"
        ln -sf "libnvidia-encode.so.1" "$LIB32_DIR/libnvidia-encode.so"
    fi

    # 32-bit VDPAU symlinks
    if [ -f "$LIB32_DIR/libvdpau_nvidia.so.$VER" ]; then
        ln -sf "libvdpau_nvidia.so.$VER" "$LIB32_DIR/libvdpau_nvidia.so.1"
    fi
fi

# 8. Vulkan manifests. The container toolkit normally provides the 64-bit one.
mkdir -p /etc/vulkan/icd.d
api=$(sed -n 's/.*"api_version"[^"]*"\([0-9.]*\)".*/\1/p' "$EXTRACT_DIR"/nvidia_icd.json* 2>/dev/null | head -n 1)
write_icd() {
    printf '{\n  "file_format_version": "1.0.0",\n  "ICD": {"library_path": "%s", "api_version": "%s"}\n}\n' \
        "$1" "${api:-1.3.277}" > "$2"
}
write_icd "$LIB32_DIR/libGLX_nvidia.so.0" /etc/vulkan/icd.d/nvidia_icd.i686.json
if [ ! -e /etc/vulkan/icd.d/nvidia_icd.json ] && [ ! -e /usr/share/vulkan/icd.d/nvidia_icd.json ]; then
    write_icd libGLX_nvidia.so.0 /etc/vulkan/icd.d/nvidia_icd.json
fi

# 9. Update dynamic linker cache and clean up
ldconfig
rm -rf "$EXTRACT_DIR"

echo "$LOG_PREFIX Successfully synchronized 64-bit and 32-bit NVIDIA userspace libraries for driver $VER."
