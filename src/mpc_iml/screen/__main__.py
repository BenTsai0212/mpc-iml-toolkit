"""`python -m mpc_iml.screen`: start the screen and open its page (#330)."""

import argparse
import sys
import threading
import webbrowser
from collections.abc import Sequence

from mpc_iml.screen.server import CONTROL_PORT, HTTP_PORT, REPLY_PORT, PortTaken, Screen


def main(argv: Sequence[str] | None = None, stop: threading.Event | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m mpc_iml.screen",
        description="Show what play-set hears and where the band goes, on a page on this computer.",
    )
    parser.add_argument("--port", type=int, default=HTTP_PORT, help="HTTP port of the page")
    parser.add_argument(
        "--engine-port", type=int, default=CONTROL_PORT, help="the engine's control port"
    )
    parser.add_argument(
        "--reply-port", type=int, default=REPLY_PORT, help="the port the screen listens on"
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="do not open the page in the browser"
    )
    args = parser.parse_args(argv)
    screen = Screen(args.port, args.engine_port, args.reply_port)
    try:
        screen.start()
    except PortTaken as error:
        print(error, file=sys.stderr)
        return 2
    print(f"screen: {screen.url} (Ctrl-C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(screen.url)
    try:
        (stop or threading.Event()).wait()
    except KeyboardInterrupt:
        pass
    finally:
        screen.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
