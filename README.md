<div align="center">

<img src="shared/favicon.svg" alt="" width="112" height="112" />

# COUCHLANE

**Your own cloud gaming server, in one container**

Steam, Heroic and emulators on a Linux machine without a monitor, played from a browser or a desktop application.

[![GitHub Release](https://img.shields.io/github/v/release/DimitriTimoz/couchlane?style=for-the-badge&color=3b82f6)](https://github.com/DimitriTimoz/couchlane/releases/latest)
[![Docker Image](https://img.shields.io/badge/Docker-ghcr.io-2563eb?style=for-the-badge&logo=docker&logoColor=white)](https://github.com/DimitriTimoz/couchlane/pkgs/container/couchlane)
[![Protocol](https://img.shields.io/badge/Protocol-WebTransport%20%2F%20QUIC-6366f1?style=for-the-badge)](https://github.com/DimitriTimoz/couchlane)
[![Client](https://img.shields.io/badge/Desktop%20Client-Tauri%20v2%20(Rust)-10b981?style=for-the-badge&logo=tauri&logoColor=white)](https://github.com/DimitriTimoz/couchlane/releases/latest)
[![GPU Support](https://img.shields.io/badge/GPU-NVIDIA%20%7C%20AMD%20%7C%20Intel-f59e0b?style=for-the-badge)](https://github.com/DimitriTimoz/couchlane)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg?style=for-the-badge)](LICENSE)

<br/>

<img src="docs/images/hero.png" alt="The home screen of Couchlane" width="100%" style="border-radius: 8px; box-shadow: 0 8px 24px rgba(0,0,0,0.5);" />

</div>

---

## Overview

Couchlane runs your games on a Linux server and streams them with
[Kyber](https://gitlab.com/kyber), the low-latency protocol made by VideoLAN developers. The GPU
renders and encodes, and no monitor or dummy plug is needed.

- **Moments you can play**: save a moment of a console game, and it is kept with its picture and the minute before it. Go on from there whenever you want, or send the link: your friend watches it, then plays on from that exact second in a browser, without an account or an installation. Your own progress never changes, and you get the last minute of their try.
- **Go on where you left**: a console game opens at the exact place where you closed it.
- **Made for large libraries**: the games of Steam, Epic, GOG, Amazon and your consoles in one place, with covers, your own collections, search, sorting and a jump to any letter. Choose a game and it starts, without passing through its store.
- **Games from anywhere**: a game that is in no store is added from a link, a file of your device or the browser of the server. Archives are extracted, installers for Windows run on the screen with Proton, and the game is then in the library like any other.
- **One menu for everything**: Steam, Heroic, RetroArch, Eglantine (Nintendo Switch), a browser and a desktop. Hold the Guide button for the quick menu: windows of the game, screenshot, text, volume. Going back to the home screen leaves the game running.
- **Only a controller in your hands**: it becomes a mouse when Steam asks a question, in the browser and on the desktop, and for the launcher of any publisher with one choice in the quick menu.
- **Videos of your games**: record from the quick menu, or keep the last minute ready and save it after a great moment. Made on the server in full quality, without the menu in the picture, and playable from the sofa.
- **Smooth on any machine**: limit the frames of each game, and show its frame rate, GPU and memory over the picture. Both change at once, without restarting the game, for the games of every store.
- **Play together from anywhere**: send a link, and a friend joins the running game with a controller or a phone. They see your screen, play while a game is in front, and can do nothing else on your server, and their connection does not slow down yours.
- **Talk in your games**: the web client gives the microphone of your device to the game.
- **Your saves are kept**: they are backed up after each game with [Ludusavi](https://github.com/mtkennerly/ludusavi), and any of the last five versions can be restored.
- **Nobody is playing**: pause the game, or close it after a time you choose.
- **NVIDIA, AMD, Intel or no GPU**: the encoder and the display driver are chosen at startup, with a fallback when one does not work.
- **The size of your screen**: the virtual display follows the resolution and frame rate of the client, and the bitrate follows the connection.
- **On a phone or a tablet**: a controller and a trackpad on the screen, with buttons that can be moved.
- **Two clients**: any recent browser, or an application for macOS, Windows and Linux with the native Kyber player. Wired Xbox controllers work on a Mac, and a sleeping server is woken up with Wake-on-LAN.
- **ROM library**: upload files of any size, continue after a network cut, extract archives, and get Switch keys and firmware put in the right place.
- **Safe by default**: a password is generated when you do not choose one, every request needs a login, and the container is not privileged.

| Library | Quick menu, over the game |
| :---: | :---: |
| ![Library](docs/images/library.png) | ![Quick menu](docs/images/quick_menu.png) |

| Web client | Desktop client |
| :---: | :---: |
| ![Web client](docs/images/web_client.png) | ![Desktop client](docs/images/desktop_client.png) |

---

## Quick start

You need a 64-bit Linux host with Docker Compose 2.24 or newer. NVIDIA cards also need the
[NVIDIA Container Toolkit](docs/INSTALLATION.md#nvidia).

```bash
git clone https://github.com/DimitriTimoz/couchlane.git
cd couchlane
cp .env.example .env
docker compose up -d
docker logs couchlane
```

The log shows the login and the detected hardware. **With an AMD or Intel GPU, or no GPU**, first
uncomment this line in `.env`, otherwise Docker refuses to start without an NVIDIA card:

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.no-nvidia.yml
```

Check the installation at any time:

```bash
docker exec couchlane couchlane doctor
```

## Play

**In a browser**: open `https://<server>:8080/webclient/`, accept the certificate and log in.
Chrome, Edge and Brave give the best results.

**With the desktop client**: download it from the
[latest release](https://github.com/DimitriTimoz/couchlane/releases/latest). It finds servers on
the local network by itself.

| Platform | Package | Player |
| :--- | :--- | :--- |
| macOS, Apple silicon | `.dmg` | native Kyber player |
| macOS, Intel | `.dmg` | browser window, Kyber has no native player for it |
| Windows | `.msi`, `.exe` | native Kyber player |
| Linux x86-64 | `.AppImage`, `.deb`, `.rpm` | native Kyber player |

### Shortcuts

In the home screen, `LB` and `RB` change the screen, `LT` and `RT` jump to the next letter, `Y` shows the
options of a game and View searches. With a keyboard, typing on the Games screen searches.

| Input | Action |
| :--- | :--- |
| Hold Guide, or Select + Start | Quick menu, the game keeps running |
| Press Guide | The overlay of Steam |
| `Ctrl+Alt+Home` | Home screen, the game keeps running |
| `Super+Space` | Quick menu |
| `Super+Tab` | Next window of the game |
| `Super+S` | Screenshot |
| `Super+Q` or `Alt+F4` | Close the window in front |
| `Super+F11` | Fullscreen window |
| `F10` | Menu of the web client. Its settings change this key, and add others for a screenshot, a video, the microphone, the sound or the statistics |
| `Ctrl+Q` (`Cmd+Q` on a Mac) | Leave the native player |

## Documentation

- [Installation](docs/INSTALLATION.md): GPUs, ROMs, remote access, updates and troubleshooting
- [Architecture](docs/ARCHITECTURE.md): how the parts work together
- [Desktop client](desktop-client/README.md)
- [Contributing](CONTRIBUTING.md)

---

## Legal Disclaimer & Emulation Notice

Couchlane is an infrastructure platform and integration environment for personal remote gaming and home-server virtualization.

- **No Copyrighted Files**: Couchlane does not host, distribute, or bundle copyrighted ROMs, Nintendo Switch system encryption keys (`prod.keys`, `title.keys`), or official console firmware images (`.nca`).
- **User Responsibility**: Users must provide their own legally acquired game backups, encryption keys, and system firmware extracted from hardware they own, in full compliance with local copyright legislation.
- **Independent project**: Couchlane streams with [Kyber](https://gitlab.com/kyber), but it is not affiliated with, endorsed by or supported by Kyber SAS or VideoLAN. "Kyber" is their name, used here only to say which software this project builds on. A few folders and volumes still carry it, from before the project had a name of its own.
- **Trademarks**: Steam and the Steam logo are trademarks or registered trademarks of Valve Corporation. Nintendo Switch is a trademark of Nintendo Co., Ltd. Epic Games is a trademark of Epic Games, Inc. All other product names, trademarks, and registered trademarks belong to their respective holders.

---

## License

This project is open-source software licensed under the **GNU General Public License v3.0 (GPLv3)**. See the [LICENSE](LICENSE) file for the full license text.
