# Architecture

One container runs the display, the applications and the stream. Two clients talk to it.

```text
 Browser: webclient/          Desktop client: desktop-client/
          |                             |
          |  8080 TCP and UDP: video, sound, inputs (Kyber)
          |  8081 TCP: control API (sessions, games, saves, files)
          |  8082 UDP: discovery on the local network
          v                             v
 +---------------- container ------------------------------------+
 |  kycontroller (stream)          control (server/couchlane) |
 |     captures the X display         |                          |
 |     creates virtual inputs         | unix socket              |
 |                                    v                          |
 |  X server  <---  openbox  <---  session manager               |
 |                                    |-- hub (Chrome kiosk)     |
 |                                    `-- one application        |
 +---------------------------------------------------------------+
   /games: games, ROMs, saves     /home/gamer: logins, settings
```

## Startup

1. `scripts/entrypoint.sh` sets the user, then runs `couchlane setup` as root.
2. `setup` repairs the volumes, detects the GPU, installs matching NVIDIA libraries when they are
   missing, creates the certificate and the login, and writes `/run/kyber`.
3. Supervisor starts the services as the `gamer` user. Only the display server runs as root.

Setup runs at every start and never overwrites user data. Files that cannot be moved stay where
they are, and conflicts are kept in a separate folder.

## Server modules (`server/couchlane`)

| Module | Role |
| :--- | :--- |
| `gpu` | Finds GPUs, chooses the encoder, the display and the Chrome flags |
| `xserver`, `display` | Starts the X server with fallbacks, changes the resolution |
| `inputs` | Passes the keyboard and mouse of the client to the X server |
| `session`, `windows`, `processes`, `gamepads` | Hub and applications, one at a time |
| `recorder`, `captures` | Videos and screenshots, in `/games/captures`. The last minute is kept in `/dev/shm` |
| `moments` | States of console games to continue from, and their links, in `/games/moments` |
| `resume` | Lets RetroArch load the state of the last time, while the save of the cartridge is still the same |
| `performance` | Frame limit and measurements of a game, made by MangoHud, which reads its file again while the game runs |
| `pad_mouse` | Uses a controller as a mouse, and draws the pointer that the stream does not have |
| `http_api`, `auth`, `ipc` | Control API, logins, link to the session manager |
| `added`, `programs` | Games that come from no store: download, installation, and finding the program to start |
| `library`, `records`, `pictures` | Games of every store, favorites and time played, covers |
| `saves`, `captures` | Backups made by Ludusavi, screenshots |
| `storage`, `uploads`, `archives` | ROM library |
| `setup`, `migrate`, `credentials`, `streamconf`, `tls`, `launchers_setup` | Startup |
| `doctor`, `telemetry`, `discovery` | Diagnostics, statistics, local network |

It uses the Python standard library and `python3-xlib`, nothing else.

## Hardware

| GPU | Encoder | Display, in order |
| :--- | :--- | :--- |
| NVIDIA | NVENC | nvidia, nvidia-headless (when the host itself uses the GPU for a desktop), dummy |
| AMD, Intel | VA-API | xvnc (modesetting first when a monitor is connected), dummy |
| none | x264 | dummy |

The encoder is tested before it is used. `couchlane doctor` shows what was chosen and why.

## Security

- The container is not privileged. `docker-compose.yml` says what each of its permissions is for.
- The login is `AUTH_USER` and `AUTH_PASSWORD`, or a generated password. It gives a token signed with
  a secret of this server, which both the control API and Kyber accept.
- Kyber accepts tokens signed with a public development key unless another key is configured. The
  generated configuration always sets one, and a test checks it.
- Failed logins are limited per address. File paths are resolved and must stay in the library.
- An archive of a game cannot write outside of its folder, and only programs inside the folders of a game can be
  started. Adding a game runs a program that the user chose, with the rights of the `gamer` user.
- The hub gets its own token, valid until the container restarts, through the address fragment.
- The desktop client pins the certificate that the user accepted.

## Stream

Kyber is built from its pinned release with the changes in `patches/`:

| Patch | Why |
| :--- | :--- |
| `kyctl-repeated-audio-config` | A client that received the audio configuration twice stopped its sound |
| `kyctl-metrics-for-every-client` | Only the first client of a stream received the times of the frames, so the others could not follow their connection |
| `kyctl-short-video-queue`, `txproto-short-queues`, `kymux-slow-connections` | Seconds of video waited in buffers, and on a slow connection the picture stopped for good |
| `kymedia-steady-bitrate` | A single frame could take two seconds of bitrate, and each change of the bitrate sent a keyframe |
| `kyctl-compress-web-client` | The web client loads in a third of the data |
| `kyctl-bitrate-follows-connection` | Kyber keeps the bitrate that a client asks for, even when the connection does not carry it |
| `kyctl-guests`, `kynput-guests` | Every client of Kyber can do everything, so an invited friend would have the keyboard and the mouse |
| `kymedia-vaapi-low-power`, `txproto-virtual-monitor`, `txproto-capability-log` | Recent Intel GPUs, displays without a monitor, less noise in the log |

No queue between the encoder and the network holds more than a few frames. When the connection is too slow, the encoder
skips frames instead of sending late ones. The server notices that and lowers the bitrate within seconds, for every
client, then tries more from time to time. What a client asks for is only the highest bitrate, and `GET /bitrate` on the
stream port tells the one in use.

## Guests

`POST /api/guests` starts an invitation, whose token is in the link that the host sends. The subject of
this token is `guest:<invitation>`, and it opens the stream only:

- The control API accepts no subject but the user, so a guest reaches no file, setting or command.
- Kyber accepts it while `/run/kyber/invitation` names this invitation, for three guests at most. When the
  host ends it, or after 12 hours, Kyber disconnects them within seconds.
- A link that nobody has opened within 30 minutes of its creation stops working: the session manager removes
  the invitation. The page of the invitation marks it as opened with `GET /api/invited`.
- The input service of a guest drops everything but the events of a controller, without the Guide button and
  without Select and Start together, which open the menus of the host.
- These events count only while `/run/kyber/guest-play` exists. The session manager creates it when a game is
  in front, and not for the hub, a store, a browser or the desktop. Otherwise a controller would be enough to
  use them.
- A guest has an encoder and a bitrate of their own, up to 15 Mbps. The host's picture does not follow a slower
  connection.

The page of the invitation asks `GET /api/invited` for the name and the picture of the game, with the same token.

## Moments

A moment is the state of a RetroArch game, its save file, a picture and the last minute of video.

- RetroArch is started with `stdin_cmd_enable`, and the session manager writes `SAVE_STATE` on its standard input. No
  network port is opened. RetroArch can only write to the slot of the player, so its content is put back afterwards.
- When the menu opens, the state is taken at once. The game goes on behind the menu, and a moment is what the player
  saw before it.
- A moment is played with states and saves in `/run/kyber/moment`, and RetroArch does not save its settings.
- The key of a link is `<moment>.<secret>`, sent as `Authorization: Moment <key>`. It is in the fragment of the address,
  which browsers do not send to a server. `/api/shared` accepts it for this moment only, and failed attempts are limited
  like logins.
- `POST /api/shared/play` starts the moment when nobody plays, and answers with the token of an invitation (see
  Guests). The session manager ends this invitation together with the moment.
- A guest without a controller plays with the keyboard: the web client turns it into a controller, as the server drops
  every key of a guest.

## Microphone

Kyber has no sound from the client to the server. The web client records the microphone and sends it to
`POST /api/microphone`, one request after the other, each with what was recorded during the last one. The control API
plays it into a virtual microphone that PipeWire always offers, so that a game finds it when it starts. Sound that is
late is dropped. Guests have no microphone, and neither has the native player.

## Clients

The desktop client starts the native Kyber player, or, when
there is none or when the user prefers it, a browser window that contains only the stream: no login, no
second lobby and no second settings page.

The desktop client compares its version with the one of the server (`update.rs`). When the server is newer, it reads
`latest.json` in the release with that exact version, and installs the package if its signature is right and names that
version. The web client notices a new version and loads its files again.

`shared/` holds what they have in common: `library.js`, the games, is in the hub and in both clients, and
`lobby.js`, the other screens of a server, is in both clients. Each page gives them a way to call the API.
