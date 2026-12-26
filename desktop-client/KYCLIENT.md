# Bundled Kyber client

The packages include the separate `kyclient` program and its libraries from
[Kyber Desktop 0.30.0](https://gitlab.com/kyber/apps/kyber-desktop/-/tree/0.30.0):

| System | Requirement |
| :--- | :--- |
| Linux x86-64 | Ubuntu 24.04 or as recent, with `libinput10 libva2 libva-drm2 libva-wayland2 libva-x11-2 libvdpau1` |
| macOS 15 | Apple silicon |
| Windows x86-64 | Windows 10 |

`scripts/prepare_kyclient_sidecar.sh` downloads the builds published by Kyber and checks their checksums.

## Change on macOS

The SDL 2 library is replaced by [sdl2-compat](https://github.com/libsdl-org/sdl2-compat) and
[SDL 3](https://github.com/libsdl-org/SDL), built with [libusb](https://github.com/libusb/libusb), to support wired Xbox
controllers. It also gets controllers from `helper/controller.c`, which takes them back from other applications. `scripts/build_sdl_macos.sh` contains the versions and the build steps. Their licenses are in
`SDL-LICENSES.txt`.

## License and sources

Kyber Desktop is copyright Kyber SAS and is redistributed under the GNU Affero
General Public License, version 3 or later. See `COPYING.AGPLv3` shipped beside
this notice. The bundled runtime libraries retain their own licenses.

The programs come from the build jobs of the release:
[Ubuntu](https://gitlab.com/kyber/apps/kyber-desktop/-/jobs/19049118359),
[macOS](https://gitlab.com/kyber/apps/kyber-desktop/-/jobs/19049118364) and
[Windows](https://gitlab.com/kyber/apps/kyber-desktop/-/jobs/19049118360).
The [source at the exact revision](https://gitlab.com/kyber/apps/kyber-desktop/-/tree/14116218cafaf7ecce0fa9753c6ffe2fa5ca5f78)
includes the build scripts, dependency build recipes, and pinned submodules.
To retrieve the source and its submodules:

```sh
git clone https://gitlab.com/kyber/apps/kyber-desktop.git
cd kyber-desktop
git checkout 14116218cafaf7ecce0fa9753c6ffe2fa5ca5f78
git submodule update --init --recursive
```
