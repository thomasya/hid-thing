#!/usr/bin/env python3
"""
Hardware Input Discovery & Event Monitor for Spotify Car Thing
Detects input nodes (/dev/input/event*) and displays real-time events.
"""
import sys
import select
import evdev

def main():
    print("=" * 65)
    print(" Spotify Car Thing Hardware Input Discovery Utility")
    print("=" * 65)

    try:
        devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
    except Exception as e:
        print(f"[-] Error scanning /dev/input: {e}")
        print("[-] Ensure you are running with root privileges (sudo).")
        sys.exit(1)

    if not devices:
        print("[-] No input devices detected in /dev/input/!")
        sys.exit(1)

    print(f"[*] Found {len(devices)} input device(s):")
    for dev in devices:
        print(f"  • {dev.path:20} -> Name: '{dev.name}' (Phys: {dev.phys})")

    print("\n[*] Starting live event monitor. Perform physical actions on Car Thing:")
    print("    - Touch and drag across screen")
    print("    - Spin rotary dial")
    print("    - Click rotary dial")
    print("    - Press preset buttons (1, 2, 3, 4) and back button")
    print("Press Ctrl+C to stop.\n")

    dev_fd_map = {dev.fd: dev for dev in devices}

    try:
        while True:
            r, _, _ = select.select(dev_fd_map.keys(), [], [])
            for fd in r:
                dev = dev_fd_map[fd]
                try:
                    for ev in dev.read():
                        if ev.type == evdev.ecodes.EV_SYN:
                            continue
                        ev_type_name = evdev.ecodes.EV.get(ev.type, f"TYPE_{ev.type}")
                        print(f"[{dev.path}] {dev.name[:18]:18} | {ev_type_name:12} | Code: {ev.code:4} | Val: {ev.value}")
                except Exception as read_err:
                    print(f"[-] Error reading {dev.path}: {read_err}")
    except KeyboardInterrupt:
        print("\n[*] Input identification monitor stopped.")

if __name__ == "__main__":
    main()
