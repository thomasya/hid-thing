#!/usr/bin/env python3
"""Entrypoint for the Spotify Car Thing Standalone Bluetooth HID Controller."""

import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from carthing_hid.controller import CarThingHID  # noqa: E402


def main():
    app = CarThingHID(base_dir=SCRIPT_DIR)
    try:
        app.run()
    except KeyboardInterrupt:
        print("\n[*] Stopping Car Thing HID...")
        sys.exit(0)


if __name__ == "__main__":
    main()
