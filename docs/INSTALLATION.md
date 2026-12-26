# Installation

1. [Requirements](#requirements)
2. [Install the server](#install-the-server)
3. [Settings](#settings)
4. [GPUs](#gpus)
5. [Games and ROMs](#games-and-roms)
6. [Remote access](#remote-access)
7. [Clients](#clients)
8. [Updating](#updating)
9. [Troubleshooting](#troubleshooting)

## Requirements

- A 64-bit Linux host (Ubuntu 22.04 or newer, Debian 12, Fedora, Arch, Proxmox VE)
- Docker Engine 24 and Docker Compose 2.24, or newer
- For virtual controllers, the `uinput` kernel module:

  ```bash
  echo uinput | sudo tee /etc/modules-load.d/uinput.conf
  sudo modprobe uinput
  ```

| Port | Purpose |
| :--- | :--- |
| 8080 TCP and UDP | Web client and stream |
| 8081 TCP | Control API: login, resolution, ROM library |
| 8082 UDP | Discovery on the local network, optional |

## Install the server

```bash
git clone https://github.com/DimitriTimoz/couchlane.git
cd couchlane
cp .env.example .env
```

With an AMD or Intel GPU, or no GPU, uncomment this line in `.env`:

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.no-nvidia.yml
```

Then start it and read the login in the log:

```bash
docker compose up -d
docker logs couchlane
```

`docker compose build` builds the image from the sources instead of using the published one. It takes
about an hour, because Kyber and its FFmpeg are compiled.

## Settings

Every setting is in `.env` and explained in [.env.example](../.env.example). Apply a change with
`docker compose up -d`.

`config/launchers.json` is the list of applications of the hub. An entry needs an `id`, a `name` and a
`command`. An application that is not installed is shown as such.

Preferences such as the time before an idle game is closed are in the Settings screen of the hub and of the web
client. They are kept in the `kyber_config` volume.

### Permissions of the container

The container is not privileged. `docker-compose.yml` lists what it gets and why:

| Permission | Reason |
| :--- | :--- |
| `/dev/uinput` | Creates the virtual controllers, keyboards and mice |
| `c 13:*` and `/dev/input` | Reads the ones that appear while playing |
| `SYS_NICE` | Sound and stream run before the games |
| `seccomp`, `apparmor`, `systempaths` unconfined | Lets Steam, Proton and Chrome create their own sandboxes |

On a host where something of this does not work, `privileged: true` in a `docker-compose.override.yml` gives every
permission. Please report it.

## GPUs

The GPU, the encoder and the display are detected at startup. If one does not work, the next one is
tried. `docker exec couchlane couchlane doctor` shows the result.

### NVIDIA

Install the driver on the host, then the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html):

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

The toolkit does not provide everything that Xorg and 32-bit games need. At the first start, and after a
driver update, the container downloads the missing libraries of the same version from NVIDIA.

The driver lets one program at a time control the video outputs. When the host shows a desktop or a login
screen on the same GPU, the container uses the `nvidia-headless` display: games are rendered by the GPU as
usual, but VSync has no effect. Set a frame limit in games that use more of the GPU than you want.

Run a single Couchlane container per host: virtual keyboards and controllers are visible to all of them.

### AMD and Intel

Use `docker-compose.no-nvidia.yml` as shown above. Mesa and the VA-API drivers are in the image. The
virtual display (`xvnc`) renders on the GPU and needs no monitor. When a monitor is connected, a real Xorg
is tried first.

With several GPUs, choose one with `COUCHLANE_GPU`: a vendor, a PCI address or a render node.

### AMD with rootless Podman

`COUCHLANE_DISPLAY_BACKEND=xvnc` is a GPU-accelerated virtual X11 display without a monitor, a DRM primary node, or `CAP_SYS_ADMIN`. Xvnc uses DRI3 for rendering, Kyber captures the X11 display (`xcb`), and VA-API encodes the stream. Both X11 and VNC TCP listeners are disabled; the browser still connects to Couchlane.

Map the selected Radeon render node to `/dev/dri/renderD128` inside the container. With rootless Podman, grant the host account running Podman read/write access to that node directly; a host supplementary `render` group alone may not survive the switch to `gamer` inside the container. For example, run `sudo setfacl -m "u:$(id -u):rw" /dev/dri/renderD128` from the account running Podman. Apply that permission through your host's device rules if it needs to persist when the node is recreated.

For the `keep-id` mapping below, leave `PUID=1000` and `PGID=1000` in `.env`. If you choose different in-container IDs, change the `uid` and `gid` in `keep-id` to match. For a graphics-only smoke test using an image built from this source:

```bash
podman run --rm --name couchlane \
  --userns=keep-id:uid=1000,gid=1000 --user 0:0 \
  --device /dev/dri/renderD128:/dev/dri/renderD128 \
  -e COUCHLANE_DISPLAY_BACKEND=xvnc -e LAUNCHER=desktop \
  --env-file .env \
  -p 127.0.0.1:8080:8080/tcp -p 127.0.0.1:8081:8081/tcp \
  couchlane:latest
```

Open `https://localhost:8080/webclient/` and set Connection to WebSocket, because this command publishes no UDP port. Add your normal storage and input configuration for daily use. To confirm GPU rendering, run `podman exec couchlane couchlane doctor`; OpenGL should name the Radeon GPU, not `llvmpipe`. If a Vulkan app stalls with FIFO presentation, try `MESA_VK_WSI_PRESENT_MODE=immediate` for that app. This setting disables waiting for vertical refresh.

With rootful Docker, pass the same render node using `--device` and omit the Podman `--userns=keep-id` option. Couchlane adds `gamer` to the device's mapped group if needed; it does not change the device permissions. With Docker user namespace remapping, the device group must be mapped or `gamer` must already have access.

### Without a GPU

Everything works, but games are drawn by the CPU. This is enough for the interface and simple 2D games.

## Games and ROMs

```text
/games/
|-- steam/steamapps/      Steam game library
|-- heroic/prefixes/      Heroic Wine/Proton prefixes
|-- retroarch/            RetroArch cores, BIOS, saves, states, config
|-- bios/                 Shared emulator BIOS files
|-- added/                Games that come from no store, and Proton for them
|-- downloads/            Files of the browser, of links and of uploads for these games
|-- saves/                Standalone emulator saves
`-- roms/
    |-- eglantine/
    |   |-- games/        Base game ROMs (.nsp, .xci, .nsz, .nup)
    |   |-- updates/      Title update patches (.nsp)
    |   |-- dlc/          Downloadable content packages (.nsp)
    |   |-- keys/         Switch encryption keys (prod.keys, title.keys)
    |   |-- firmware/     Extracted firmware components (.nca)
    |   `-- mods/         Custom game modifications
    |-- nes/, snes/, n64/, gb/, gba/, nds/, megadrive/, mastersystem/, pcengine/, ps1/, ps2/, arcade/
    |-- switch -> eglantine/games   (Backwards-compatibility symlink)
    `-- saves/            Emulator saves and memory states
```

Add files from the ROM library of the web client or of the desktop client, or copy them into the volume.
An interrupted upload continues where it stopped. The library extracts `.zip`, `.7z`, `.rar` and `.tar`
archives.

![ROM library](images/rom_library.png)

Switch keys (`*.keys`) and firmware (`.nca`) are copied to the folders of the emulator after an upload or an
extraction.

Games in these folders are in the library, with one collection for each console. A picture with the same name as
the game, such as `Some Game.png` next to `Some Game.sfc`, is its cover.

The image has a core for NES, Super Nintendo, Game Boy, Game Boy Advance, Nintendo DS, Mega Drive, Master System,
Game Gear, PC Engine and PlayStation, which also needs its BIOS in `bios/`. For Nintendo 64, PlayStation 2, PSP
(`psp/`), Dreamcast (`dreamcast/`), GameCube (`gamecube/`) and arcade games, install a core in RetroArch with
Online Updater. The games appear once there is a core for them.

### Games that are in no store

Choose **Add a game** above the library, in the hub or in a client. The game can come from:

- the browser of the server: what it downloads is offered for installation,
- a link to a file, which the server downloads and continues after an interruption,
- a file of your device, from the web client or the desktop client,
- a folder that is already in `/games`, which stays where it is.

Archives (`.zip`, `.7z`, `.rar`, `.tar.*`, `.iso`), programs for Linux (`.AppImage`, `.sh`) and for Windows (`.exe`,
`.msi`) are accepted. When the file is an installer, **Play** opens it the first time, with the controller as a mouse,
and starts the game after that. Windows games run with Proton through
[umu](https://github.com/Open-Wine-Components/umu-launcher): the first one downloads about 1 GB and uses 2 GB in
`/games/added`.

**Program and files**, in the options of the game, changes the program to start, its options, its name and its cover,
and removes the game. To update a game, install the new file with the same name: its saves and settings stay.

### Saves

After each game, its saves are copied to `/games/saves/backups` with
[Ludusavi](https://github.com/mtkennerly/ludusavi), which knows where thousands of games keep them. The last five
versions are kept. Restore one in Settings, in the hub or in the web client: the current save is backed up first.
A cloud save of the store can be newer than the restored one, and the store then asks which to keep.

### Going on where you left

Console games that RetroArch plays open at the exact place where you closed them, also after the server restarted.
**Start from the beginning**, in the options of the game, or **Restart** while it runs, ignores this place once. When you
restored an older save in the meantime, the game starts from that save. Settings can turn all of this off.

### Moments

While you play a console game, open the menu and choose **Save this moment**. The Moments screen shows what you kept,
by day, together with the screenshots and videos of every game. **Play from here** starts the game at that exact
second. It uses copies of the state and of the save, so your own progress stays as it is.

To see what led to a moment, turn on **Keep the last minute** in Settings.

**Share**, in the web client or the desktop client, makes a link. Whoever opens it sees the moment and plays on from
there, with a controller, a phone or the keyboard:

- The game runs on your server, and nothing of it is sent but the picture and the sound.
- They can play for an hour, and only while nobody else plays on the server. It closes 30 seconds after they leave.
- The last minute of their try is added to your moment, where **See their try** plays it. A new try replaces it.
- The link works until you choose **Stop sharing** or delete the moment. A friend who is playing it then leaves too.
- Your friend must reach the server, see [Remote access](#remote-access). Without your own domain, their browser warns
  about the certificate, once for port 8080 and once for port 8081.

Moments work with the consoles that RetroArch plays, when their core has save states. PC games and Nintendo Switch
games have none: their screenshots and videos are kept, but they cannot continue from there. After an update of a
core, an old moment may not open anymore.

Screenshots and videos are in `/games/captures`, moments in `/games/moments`. All can be deleted from their screen.

### Installing WebView2 for a Steam application

Launch the shortcut with Proton once to create its prefix, then close the application.
Run the following command using the shortcut's numeric Steam app ID:

```bash
docker exec --user gamer couchlane install_steam_webview2.sh APP_ID
```

Non-Steam shortcuts also have an app ID. While the shortcut is running, its
`STEAM_COMPAT_DATA_PATH` ends in that ID. The command defaults to Proton
Experimental and `SteamLinuxRuntime_4`. For a shortcut using another version,
pass its Proton and Steam Linux Runtime directory names as the second and third
arguments.

The command installs Microsoft's 64-bit Evergreen runtime only when needed.
WebView2 stays in that shortcut's Proton prefix on the `kyber_games` volume.
Keep the volume and the existing Steam shortcut when updating Couchlane. A new
shortcut or a deleted prefix can require a separate installation.

## Remote access

**Local network**: `https://<address of the server>:8080/webclient/`.

**Tailscale or another VPN**: the simplest way to play from outside. Use the VPN address of the server, and add
it to `COUCHLANE_TLS_NAMES` so that the certificate contains it.

**Your own domain**: Caddy gets a certificate that browsers accept. Point the domain to the server and set in `.env`:

```bash
DOMAIN=gaming.example.com
COMPOSE_FILE=docker-compose.yml:docker-compose.caddy.yml
```

Open 80 TCP, 443 TCP and UDP, and 8080 UDP for the stream. Ports 8080 TCP and 8081 can stay closed. The web client
is then at `https://gaming.example.com/`. If 8080 UDP cannot be opened, set Connection to WebSocket.

## Clients

**Web client**: Chrome, Edge and Brave are recommended. The first connection shows a certificate warning, because
the server signs its own certificate.

**Desktop client**: see [its documentation](../desktop-client/README.md). At the first connection it shows the
fingerprint of the server. Compare it with the one printed by `couchlane doctor`.

## Updating

```bash
git pull
docker compose pull
docker compose up -d --remove-orphans
```

Games and settings are in volumes and are kept.

The clients follow the server. The web client loads its new pages by itself. The desktop client, from version 2.1.0,
installs the release with the version of the server when you open that server, then starts again. It never installs a
version that is newer than the server, so both always match. It needs access to GitHub. A `.deb` or `.rpm` package asks
for the password of the system. Version 2.0.0 has to be updated by hand one last time.

Compare your `docker-compose.yml` with the new one if you changed it: the container does not need
`privileged: true` anymore.

### From 2.1 or older

The project was called Kyber Gaming. The names that were left of it are now `couchlane`:

| | Before | Now |
|---|---|---|
| Container and Compose service | `kyber-gaming` | `couchlane` |
| Command in the container | `kyber-gaming doctor` | `couchlane doctor` |
| Settings in `.env` | `KYBER_PORT`, `KYBER_GPU`... | `COUCHLANE_PORT`, `COUCHLANE_GPU`... |

- The old command and the old settings still work.
- `--remove-orphans` above removes the container with the old name. Without it, both would use the same ports.
- In a `docker-compose.override.yml`, rename the service to `couchlane`. Scripts that name the container need it too.
- An installation that keeps its own `docker-compose.yml` keeps its container name, and works as before.
- The volumes (`kyber_games`, `kyber_config`), the `kyber_tls` folder and `/etc/kyber` keep their names, so that no game,
  save or login has to be moved.

### From 2.0

The repository and the image are now called `couchlane`. The old addresses still work, and the image is published under
both names. Stay in the folder you have: Docker Compose names the volumes after it, so a new folder would start without
your games and settings.

### From 1.0

- **Login**: the published default password `kybergaming` no longer works. Without `AUTH_PASSWORD`, one is generated:
  read it with `docker logs couchlane`.
- **AMD and Intel**: instead of editing `docker-compose.yml`, set `COMPOSE_FILE` in `.env`.
- **Caddy**: `docker-compose.caddy.yml` now completes `docker-compose.yml`. Set `COMPOSE_FILE` and `DOMAIN` in `.env`.
- **Settings** written directly in `docker-compose.yml` move to `.env`.
- **Desktop client**: 1.0 clients cannot control a newer server. The new application is called Couchlane and is installed
  beside the old one, which can be removed. It keeps your servers.
- **Shortcuts**: `F1`, `F11` and `Shift+Esc` belong to the games again. See the [new ones](../README.md#shortcuts).

## Troubleshooting

Start with the diagnostics, which end with a list of problems and what to do:

```bash
docker exec couchlane couchlane doctor
```

| Problem | What to do |
| :--- | :--- |
| Docker: `could not select device driver "nvidia"` | Install the NVIDIA Container Toolkit, or use `docker-compose.no-nvidia.yml` |
| The video never starts | Open 8080 UDP, or set Connection to WebSocket |
| The picture stutters | Lower the bitrate, use a cable, show Statistics in the menu of the web client |
| Controllers do nothing | `sudo modprobe uinput` on the host, then restart the container |
| A launcher ignores the controller | Hold Guide, then choose "Use the controller as a mouse" |
| Windows games of Steam do not start | Look at the `sandbox` line of `couchlane doctor`. On Ubuntu 24.04 hosts, it says which setting to change |
| Docker: `no such file /dev/uinput` | Load the `uinput` module, see [Requirements](#requirements) |
| An application does not start | Its output is in `/tmp/couchlane-logs` in the container |
| A game is frozen | Go back to the hub and close it there. It is killed if it does not answer |

The log of each service is in `/var/log/supervisor`. To list or restart them:

```bash
docker exec couchlane supervisorctl status
docker exec couchlane supervisorctl restart control
```
