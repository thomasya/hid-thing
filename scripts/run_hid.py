#!/usr/bin/env python3
"""Entrypoint for the Spotify Car Thing Standalone Bluetooth HID Controller."""

import argparse
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_SRC_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "src")

# Resolve carthing_hid whether deployed flat in /var/lib/carthing-hid/ or run from repo checkout
for candidate in (SCRIPT_DIR, REPO_SRC_DIR):
    if os.path.isdir(os.path.join(candidate, "carthing_hid")) and candidate not in sys.path:
        sys.path.insert(0, candidate)

from carthing_hid.controller import CarThingHID  # noqa: E402


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Spotify Car Thing Bluetooth Classic HID Controller")
    parser.add_argument("--standalone", action="store_true", help="Skip stopping stock services on boot")
    parser.add_argument(
        "--ui",
        choices=("wayland", "ws-ipc", "sock", "headless"),
        default="wayland",
        help="Display or IPC UI adapter (default: wayland)",
    )
    parser.add_argument("--port", type=int, default=8766, help="Localhost WebSocket port for --ui ws-ipc")
    parser.add_argument("--sock", default="/tmp/carthing-hid.sock", help="Unix socket path for --ui sock")
    parser.add_argument("--no-evdev", action="store_true", help="Disable direct /dev/input/event* polling")
    parser.add_argument("--keep-bluez", action="store_true", help="Attach to running bluetoothd if present")
    parser.add_argument(
        "--ignore-back-btn",
        action="store_true",
        help="Let the host launcher (e.g. DeskThing) own the physical Back button; use on-screen MODE pill instead",
    )
    parser.add_argument("--adapter", default="hci0", help="Bluetooth HCI adapter name (default: hci0)")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    standalone = args.standalone or (os.environ.get("CARTHING_STANDALONE") == "1")
    app = CarThingHID(
        adapter=args.adapter,
        base_dir=SCRIPT_DIR,
        ui_mode=args.ui,
        ipc_port=args.port,
        ipc_sock=args.sock,
        enable_evdev=not args.no_evdev,
        keep_bluez=args.keep_bluez,
        ignore_back_btn=args.ignore_back_btn,
        standalone=standalone,
    )
    try:
        app.run()
    except KeyboardInterrupt:
        print("\n[*] Stopping Car Thing HID...")
        if app.ui:
            app.ui.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
