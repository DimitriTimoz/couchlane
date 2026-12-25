# ==============================================================================
# Multi-stage Dockerfile for Headless Cloud Gaming with Kyber, Steam & Heroic
# Target OS: Ubuntu 24.04 LTS (Noble Numbat)
# ==============================================================================

# ------------------------------------------------------------------------------
# Stage 1: Build Kyber Desktop Host and Web Client
# ------------------------------------------------------------------------------
FROM ubuntu:24.04 AS kyber-builder

ENV DEBIAN_FRONTEND=noninteractive

# Install compilation prerequisites
RUN apt-get update && apt-get install -y \
    build-essential cmake ninja-build pkg-config \
    llvm-18-dev libclang-18-dev clang libssl-dev \
    autoconf libtool curl git wget unzip \
    python3 python3-pip python3-setuptools python3-mako python3-venv \
    python3-jinja2 \
    lua5.4 liblua5.4-dev \
    autopoint gettext bison flex nasm help2man \
    libdrm-dev libgbm-dev glslang-dev liblcms2-dev libpulse-dev \
    libxcb-xkb-dev libxkbcommon-dev libxcb-xtest0-dev \
    libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev \
    libwayland-dev wayland-protocols libvulkan-dev \
    libevdev-dev libudev-dev libinput-dev \
    libsdl2-dev libva-dev libvdpau-dev libasound2-dev \
    ca-certificates \
    && pip3 install --break-system-packages meson \
    && rm -rf /var/lib/apt/lists/*

# Install Rust & cargo-c
ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:$PATH

RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain 1.101.0 && \
    cargo install --locked cargo-c@0.10.28

# 1. Clone kyctl and checkout all dependencies (kymux, kyutil, kynput, kymedia) into /src
WORKDIR /src
COPY patches/ /tmp/patches/
# Pinned upstream release. Bump together with webclient/ and scripts/prepare_kyclient_sidecar.sh.
ARG KYBER_VERSION=0.30.0
RUN git clone --depth 1 --branch "${KYBER_VERSION}" https://gitlab.com/kyber.stream/core/kyctl.git && \
    cd kyctl && \
    git apply /tmp/patches/kyctl-repeated-audio-config.patch \
        /tmp/patches/kyctl-metrics-for-every-client.patch \
        /tmp/patches/kyctl-short-video-queue.patch \
        /tmp/patches/kyctl-compress-web-client.patch \
        /tmp/patches/kyctl-bitrate-follows-connection.patch \
        /tmp/patches/kyctl-guests.patch && \
    sed -i '/git_clone "core\/kymux.git"/a git -C kymux apply /tmp/patches/kymux-slow-connections.patch || exit 1' build-linux.sh && \
    grep -q kymux-slow-connections build-linux.sh && \
    sed -i 's|git@gitlab.com:${ROOT_NAMESPACE}/|https://gitlab.com/kyber.stream/|g' build-linux.sh && \
    sed -i 's|git@gitlab.com:|https://gitlab.com/|g' build-linux.sh && \
    sed -i "s|git clone |git clone --depth 1 --branch ${KYBER_VERSION} |g; s|REF=\"main\"|REF=\"${KYBER_VERSION}\"|g" build-linux.sh && \
    grep -q "REF=\"${KYBER_VERSION}\"" build-linux.sh && \
    mkdir -p /opt/kyber/bin /opt/kyber/lib && \
    ./build-linux.sh -k -s -o /opt/kyber build-kycontroller

# 2. Build kynput (kynputserver for remote input injection)
WORKDIR /src/kynput
RUN git apply /tmp/patches/kynput-guests.patch && \
    sed -i 's|git@gitlab.com:${ROOT_NAMESPACE}/|https://gitlab.com/kyber.stream/|g' build-linux.sh && \
    sed -i 's|git@gitlab.com:|https://gitlab.com/|g' build-linux.sh && \
    git submodule update --init --depth 1 && \
    ./build-linux.sh -s -o /opt/kyber

# 3. Build kymedia (kyavserver for audio/video capture and encoding)
WORKDIR /src/kymedia
RUN git apply /tmp/patches/kymedia-vaapi-low-power.patch \
        /tmp/patches/kymedia-steady-bitrate.patch && \
    apt-get update && apt-get install -y --no-install-recommends \
        libv4l-dev libxcb-shm0-dev libxcb-randr0-dev libedit-dev libcap-dev && \
    rm -rf /var/lib/apt/lists/* && \
    git submodule update --init --depth 1 subprojects/txproto subprojects/libavconv && \
    git -C subprojects/txproto apply /tmp/patches/txproto-virtual-monitor.patch \
        /tmp/patches/txproto-capability-log.patch \
        /tmp/patches/txproto-short-queues.patch && \
    sed -i 's|git@gitlab.com:${ROOT_NAMESPACE}/|https://gitlab.com/kyber.stream/|g' build-linux.sh && \
    sed -i 's|git@gitlab.com:|https://gitlab.com/|g' build-linux.sh && \
    sed -i 's|"-Dbuild_server=enabled"|"-Dbuild_server=enabled" "-Dbuild_client=disabled"|g' build-linux.sh && \
    ./build-linux.sh -o /opt/kyber


# ------------------------------------------------------------------------------
# Stage 2: Final Runtime Gaming Image
# ------------------------------------------------------------------------------
FROM ubuntu:24.04

LABEL description="Headless cloud gaming with Kyber streaming, Steam, Heroic and emulators"

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=en_US.UTF-8 \
    LANGUAGE=en_US:en \
    LC_ALL=en_US.UTF-8 \
    RESOLUTION=1920x1080 \
    REFRESH_RATE=60 \
    LAUNCHER=menu \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=all

SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

# 1. 32-bit packages (Steam, Wine), multiverse and locales
RUN dpkg --add-architecture i386 && \
    apt-get update && \
    apt-get install -y --no-install-recommends software-properties-common locales curl wget ca-certificates && \
    add-apt-repository -y multiverse && \
    locale-gen en_US.UTF-8 && \
    rm -rf /var/lib/apt/lists/*

# 2. Display server, window manager, audio and system tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    xserver-xorg \
    xserver-xorg-video-dummy \
    xserver-xorg-input-libinput \
    xserver-xorg-input-evdev \
    x11-xserver-utils \
    x11-utils \
    xauth \
    openbox \
    tint2 \
    pcmanfm \
    xfce4-terminal \
    adwaita-icon-theme \
    fonts-liberation \
    fonts-noto-core \
    fonts-noto-cjk \
    dbus \
    dbus-x11 \
    supervisor \
    openssl \
    python3 \
    python3-xlib \
    pciutils \
    kmod \
    psmisc \
    procps \
    udev \
    xdg-utils \
    zenity \
    7zip \
    7zip-rar \
    unzip \
    pipewire \
    pipewire-pulse \
    wireplumber \
    libspa-0.2-modules \
    pulseaudio-utils \
    libasound2-plugins \
    && rm -rf /var/lib/apt/lists/*

# 3. Graphics and video drivers. Intel needs iHD (Broadwell and later) and i965 (older).
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libgl1:i386 \
    libegl1 libegl1:i386 \
    libgl1-mesa-dri libgl1-mesa-dri:i386 \
    libvulkan1 libvulkan1:i386 \
    mesa-vulkan-drivers mesa-vulkan-drivers:i386 \
    libdrm-amdgpu1 libdrm-amdgpu1:i386 \
    mesa-va-drivers \
    mesa-vdpau-drivers \
    intel-media-va-driver-non-free \
    i965-va-driver \
    mesa-utils \
    vulkan-tools \
    vainfo \
    && rm -rf /var/lib/apt/lists/*

# 4. Libraries used by the Kyber server
RUN apt-get update && apt-get install -y --no-install-recommends \
    libevdev2 \
    libinput10 \
    libva2 \
    libva-x11-2 \
    libva-drm2 \
    libvdpau1 \
    libv4l-0 \
    libsdl2-2.0-0 \
    libxcb-xkb1 \
    libxkbcommon0 \
    libxcb-xtest0 \
    libxcb-shm0 \
    libxcb-randr0 \
    libusb-1.0-0 \
    libopengl0 \
    && rm -rf /var/lib/apt/lists/*

# Ubuntu Noble's TigerVNC package predates render-node support. Use the upstream Noble build.
ARG TIGERVNC_VERSION=1.16.2
ARG TIGERVNC_SHA256=55048dedc7707b9a242740711569b3ab96178f968437d29d4f86bbad7cce6162
RUN curl -fsSL --retry 3 --retry-delay 2 \
        "https://downloads.sourceforge.net/project/tigervnc/stable/${TIGERVNC_VERSION}/ubuntu-24.04LTS/amd64/tigervncserver_${TIGERVNC_VERSION}-1ubuntu1_amd64.deb" \
        -o /tmp/tigervncserver.deb && \
    printf '%s  %s\n' "$TIGERVNC_SHA256" /tmp/tigervncserver.deb | sha256sum -c - && \
    apt-get update && apt-get install -y --no-install-recommends /tmp/tigervncserver.deb && \
    rm -f /tmp/tigervncserver.deb && rm -rf /var/lib/apt/lists/*

# 5. Steam
RUN echo "steam steam/question select I AGREE" | debconf-set-selections && \
    echo "steam steam/license note ''" | debconf-set-selections && \
    apt-get update && apt-get install -y --no-install-recommends steam-installer && \
    rm -rf /var/lib/apt/lists/*

# 6. Google Chrome (hub and browser), from its signed repository
RUN curl -fsSL --retry 3 https://dl.google.com/linux/linux_signing_key.pub -o /usr/share/keyrings/google-chrome.asc && \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.asc] https://dl.google.com/linux/chrome/deb/ stable main" \
        > /etc/apt/sources.list.d/google-chrome.list && \
    apt-get update && apt-get install -y --no-install-recommends google-chrome-stable && \
    rm -f /etc/cron.daily/google-chrome && rm -rf /var/lib/apt/lists/*

# 7. Heroic Games Launcher
ARG HEROIC_VERSION=2.22.4
ARG HEROIC_SHA256=46aa36778f16d98a86823fc42fcb7ef47efab346ff19380165201aa373ebf70a
RUN curl -fsSL --retry 3 -o /tmp/heroic.deb \
        "https://github.com/Heroic-Games-Launcher/HeroicGamesLauncher/releases/download/v${HEROIC_VERSION}/Heroic-${HEROIC_VERSION}-linux-amd64.deb" && \
    printf '%s  %s\n' "$HEROIC_SHA256" /tmp/heroic.deb | sha256sum -c - && \
    apt-get update && apt-get install -y --no-install-recommends /tmp/heroic.deb && \
    rm -f /tmp/heroic.deb && rm -rf /var/lib/apt/lists/*

# 8. RetroArch with a core for each console that Ubuntu has one for, and the Eglantine emulator
RUN apt-get update && apt-get install -y --no-install-recommends \
        retroarch retroarch-assets libretro-core-info \
        libretro-nestopia libretro-snes9x libretro-gambatte libretro-mgba libretro-desmume \
        libretro-genesisplusgx libretro-beetle-pce-fast libretro-beetle-psx && \
    rm -rf /var/lib/apt/lists/*
ARG EGLANTINE_VERSION=v1.1.0
ARG EGLANTINE_SHA256=c2bb2cbf7c6fd25cbddca1f2eefbbf075c28d0e9478253a4bb2a1ceaf82770b8
COPY scripts/install_eglantine.sh /tmp/install_eglantine.sh
RUN EGLANTINE_VERSION="$EGLANTINE_VERSION" EGLANTINE_SHA256="$EGLANTINE_SHA256" \
        bash /tmp/install_eglantine.sh && rm -f /tmp/install_eglantine.sh

# 9. Ludusavi for game save backups
ARG LUDUSAVI_VERSION=0.32.1
ARG LUDUSAVI_SHA256=a7ede76ef4d475805e59c0641b5ee6009c0d26f26226b02b146371dd02a585f3
RUN apt-get update && apt-get install -y --no-install-recommends libgtk-3-0t64 && \
    rm -rf /var/lib/apt/lists/* && \
    curl -fsSL --retry 3 -o /tmp/ludusavi.tar.gz \
        "https://github.com/mtkennerly/ludusavi/releases/download/v${LUDUSAVI_VERSION}/ludusavi-v${LUDUSAVI_VERSION}-linux.tar.gz" && \
    printf '%s  %s\n' "$LUDUSAVI_SHA256" /tmp/ludusavi.tar.gz | sha256sum -c - && \
    tar -xzf /tmp/ludusavi.tar.gz --no-same-owner -C /usr/local/bin ludusavi && \
    chmod 755 /usr/local/bin/ludusavi && \
    rm -f /tmp/ludusavi.tar.gz

# 10. MangoHud limits the frames of a game and shows its measurements
ARG MANGOHUD_VERSION=0.8.4
ARG MANGOHUD_BUILD=r0.g992103e
ARG MANGOHUD_SHA256=aa0b2a009552f5e7c50baabf361267a79ea5e5c0fea440786f3b202d51f57753
RUN curl -fsSL --retry 3 -o /tmp/mangohud.tar.gz \
        "https://github.com/flightlessmango/MangoHud/releases/download/v${MANGOHUD_VERSION}/MangoHud-${MANGOHUD_VERSION}.${MANGOHUD_BUILD}.tar.gz" && \
    printf '%s  %s\n' "$MANGOHUD_SHA256" /tmp/mangohud.tar.gz | sha256sum -c - && \
    tar -xzf /tmp/mangohud.tar.gz -O MangoHud/MangoHud-package.tar | \
        tar -x --no-same-owner --no-overwrite-dir -C / ./usr/lib/mangohud ./usr/share/vulkan/implicit_layer.d && \
    rm -f /tmp/mangohud.tar.gz

# 11. umu runs the Windows games that come from no store. It downloads Proton when one is added
ARG UMU_VERSION=1.4.4
ARG UMU_SHA256=eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851
RUN curl -fsSL --retry 3 -o /tmp/umu.tar \
        "https://github.com/Open-Wine-Components/umu-launcher/releases/download/${UMU_VERSION}/umu-launcher-${UMU_VERSION}-zipapp.tar" && \
    printf '%s  %s\n' "$UMU_SHA256" /tmp/umu.tar | sha256sum -c - && \
    tar -xOf /tmp/umu.tar umu/umu-run > /usr/local/bin/umu-run && \
    chmod 755 /usr/local/bin/umu-run && \
    rm -f /tmp/umu.tar

# 12. The gamer user replaces the default user of the base image
RUN userdel -r ubuntu 2>/dev/null || true; \
    groupadd -f render && groupadd -f input && \
    useradd -m -s /bin/bash -u 1000 -U gamer && \
    usermod -aG video,audio,input,render gamer

# 13. Kyber and the project files
COPY --from=kyber-builder /opt/kyber /opt/kyber

COPY config/openbox/themes/ /usr/share/themes/
COPY config/desktop/couchlane-hub.desktop /usr/share/applications/
COPY config/pipewire/pipewire.conf.d/ /etc/pipewire/pipewire.conf.d/
COPY config/supervisor/supervisord.conf /etc/supervisor/conf.d/supervisord.conf
COPY config/openbox/rc.xml config/openbox/menu.xml config/openbox/autostart /etc/kyber/openbox/
COPY config/tint2/tint2rc /etc/kyber/tint2/
COPY config/xorg/ config/kyber/kyber_config.toml config/launchers.json VERSION /etc/kyber/
COPY scripts/make_edid.py scripts/run_kycontroller.sh scripts/install_steam_webview2.sh \
     scripts/install_nvidia_xorg.sh scripts/entrypoint.sh scripts/couchlane /usr/local/bin/
COPY server /opt/kyber/server
COPY shared /opt/kyber/shared
COPY hub /opt/kyber/hub
COPY webclient /opt/kyber/webclient
COPY shared /opt/kyber/webclient/shared
RUN mv /etc/kyber/VERSION /etc/kyber/version && \
    ln -s couchlane /usr/local/bin/kyber-gaming && \
    chmod 755 /usr/local/bin/* /etc/kyber/openbox/autostart && \
    python3 -m compileall -q /opt/kyber/server && \
    chown -R gamer:gamer /home/gamer

# 8080: stream (HTTPS and QUIC). 8081: control API. 8082: discovery on the local network.
EXPOSE 8080/tcp 8080/udp 8081/tcp 8082/udp

HEALTHCHECK --interval=15s --timeout=8s --start-period=90s --retries=4 \
    CMD curl -kfsS -o /dev/null "https://127.0.0.1:${COUCHLANE_CONTROL_PORT:-${KYBER_CONTROL_PORT:-8081}}/api/health"

WORKDIR /home/gamer
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
