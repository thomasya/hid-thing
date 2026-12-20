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
        "--start-paused",
        action="store_true",
        help="Start with input capture paused until an IPC client sends 'resume'",
    )
    parser.add_argument(
        "--send-cmd",
        metavar="CMD",
        help="Send a single IPC command (e.g. resume, pause, toggle_mode, bt_list) to --sock and exit",
    )
    parser.add_argument("--adapter", default="hci0", help="Bluetooth HCI adapter name (default: hci0)")
    return parser


def send_ipc_command(sock_path, cmd_name):
    import json
    import socket

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3.0)
        s.connect(sock_path)
        initial = s.recv(8192).decode("utf-8", "ignore").splitlines()[0]
        state = json.loads(initial)
        mode, active, bt = state.get("mode"), state.get("active"), state.get("connected")
        print(f"Connected to {sock_path} (mode={mode}, active={active}, bt={bt})")
        s.sendall((json.dumps({"cmd": cmd_name}) + "\n").encode("utf-8"))
        try:
            reply = s.recv(8192).decode("utf-8", "ignore").splitlines()[0]
            rstate = json.loads(reply)
            print(f"Sent '{cmd_name}' -> mode={rstate.get('mode')}, active={rstate.get('active')}")
        except socket.timeout:
            print(f"Sent '{cmd_name}' OK.")


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if args.send_cmd:
        send_ipc_command(args.sock, args.send_cmd)
        return
    standalone = args.standalone or (os.environ.get("CARTHING_STANDALONE") == "1")
    app = CarThingHID(
        adapter=args.adapter,
        base_dir=SCRIPT_DIR,
        ui_mode=args.ui,
        ipc_port=args.port,
        ipc_sock=args.sock,
        enable_evdev=not args.no_evdev,
        keep_bluez=args.keep_bluez,
        start_paused=args.start_paused,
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
