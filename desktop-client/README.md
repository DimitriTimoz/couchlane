# Couchlane desktop client

A small application for macOS, Windows and Linux: your servers, their ROM library, and the native Kyber player.
It is written in Rust with Tauri 2.

## Using it

- **Servers**: servers on the local network are listed by themselves. Others are added by address. The
  application asks for the login once and stores it in a file that only your user can read.
- **Certificate**: at the first connection, the application shows the fingerprint of the server. Compare it with
  `docker exec couchlane couchlane doctor`. The connection is refused if it changes later.
- **Play**: the display of the server takes the size of your screen, then the native player opens.
  `Ctrl+Q` (`Cmd+Q` on a Mac) closes it, and the application comes back.
- **Picture**: the resolution, frame rate, quality and connection are the same for every server. In the Picture settings
  of a server, "Only for" gives this one its own, for example when it is far away.
- **Updates**: when the server is newer, the application installs the same version and starts again. The packages are
  signed, and a package with another signature or another version is refused. Nothing happens during a game or an upload.
- **Browser player**: used when there is no native player (Mac with an Intel processor), or when you choose it in
  the settings. It is a window with only the stream. It needs Chrome, Edge or Brave.

### Controllers on a Mac

macOS supports Xbox controllers over Bluetooth and some of them over USB. For the others, such as the first Xbox One
controllers and many made by third parties, the player talks to the controller over USB by itself. Plug it in before or
during the game. Nothing has to be installed. This relies on SDL 3, see [KYCLIENT.md](KYCLIENT.md).

Only one application can hold such a controller, and every browser takes it, like every application that is made with
one. When this happens, the application offers to take it back. It installs a small helper once, with the password of an
administrator. From then on the controller belongs to Couchlane during a stream, whatever else is open, and to the others
again afterwards. The helper only runs during a stream and touches nothing but Xbox controllers. To remove it:

```sh
sudo sh /Applications/Couchlane.app/Contents/Resources/binaries/install-controller.sh remove
```

The browser player cannot use the helper. There, quit the other application instead.

### Files

| System | Folder |
| :--- | :--- |
| Linux | `~/.config/kyber` |
| macOS | `~/Library/Application Support/kyber` |
| Windows | `%APPDATA%\kyber` |

`config.json` holds the servers and settings. The log of the last game is `player.log`, in the local data folder of
`io.github.dimitritimoz.couchlane`. The file `web-cert-pins.json`
of older versions is no longer used: accepted certificates are remembered with the server.

## Building it

Install Rust and the Tauri command (`cargo install tauri-cli --version "^2" --locked`), then:

```bash
scripts/prepare_kyclient_sidecar.sh macos   # or linux, windows
cd desktop-client
cargo tauri dev                             # or: cargo tauri build
```

On a Mac, the first command also compiles SDL and needs Xcode and CMake. Tests: `tests/desktop.sh`.
