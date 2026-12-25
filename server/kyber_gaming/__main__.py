"""Command line: kyber-gaming <command>."""

import argparse
import sys

from . import config


def main():
    parser = argparse.ArgumentParser(prog="kyber-gaming", description="Couchlane server")
    parser.add_argument("--version", action="version", version=config.version())
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    commands.add_parser("doctor", help="check GPU acceleration, devices and services")
    commands.add_parser("status", help="show what is running")
    launch = commands.add_parser("launch", help="start an application, or go back to it")
    launch.add_argument("app", help="identifier from launchers.json, or 'desktop'")
    launch.add_argument("--restart", action="store_true", help="close it first when it is running")
    commands.add_parser("hub", help="show the hub and keep the application running")
    commands.add_parser("menu", help="show the quick menu over the running application")
    commands.add_parser("screenshot", help="save a picture of the screen")
    commands.add_parser("resume", help="go back to the running application")
    commands.add_parser("next-window", help="show the next window of the running application")
    commands.add_parser("stop", help="close the running application")
    commands.add_parser("close-window", help="close the active window")
    commands.add_parser("setup", help="prepare the container (runs at start, as root)")
    commands.add_parser("display", help="run the X server (service)")
    commands.add_parser("session", help="run the session manager (service)")
    commands.add_parser("control", help="run the control API (service)")
    steam = commands.add_parser("run-steam", help="prepare and run Steam (internal)")
    steam.add_argument("argv", nargs=argparse.REMAINDER)
    own = commands.add_parser("run-added", help="run a game that comes from no store (internal)")
    own.add_argument("game")
    args = parser.parse_args()

    if args.command == "setup":
        from . import setup
        return setup.main()
    if args.command == "display":
        from . import xserver
        return xserver.main()
    if args.command == "session":
        from . import session
        return session.main()
    if args.command == "control":
        from . import http_api
        return http_api.main()
    if args.command == "doctor":
        from . import doctor
        return doctor.main()
    if args.command == "run-steam":
        from . import steam_bootstrap
        return steam_bootstrap.run(args.argv)
    if args.command == "run-added":
        from . import added
        return added.run(args.game)

    from . import ipc
    if args.command == "screenshot":
        from . import captures
        print(captures.take(ipc.status().get("app"))["name"])
        return 0
    try:
        if args.command == "launch":
            reply = ipc.request("launch", app=args.app, restart=args.restart)
        else:
            reply = ipc.request(args.command)
    except ipc.SessionUnavailable as e:
        print(e, file=sys.stderr)
        return 1
    if reply.get("status") != "ok":
        print(reply.get("error", "failed"), file=sys.stderr)
        return 1
    print(f"{reply['state']} {reply.get('app') or ''}".strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
