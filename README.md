# Spotify Car Thing Bluetooth HID Controller

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Target: Spotify Car Thing](https://img.shields.io/badge/Hardware-Spotify%20Car%20Thing%20(Superbird)-1DB954.svg)](https://github.com/thinglabsoss)
[![Protocol: Bluetooth Classic HID](https://img.shields.io/badge/Protocol-Bluetooth%20Classic%20HID%201.1-0078D4.svg)](https://www.bluetooth.com)
[![Python: 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)

Transform your discontinued **Spotify Car Thing (Superbird)** into a standalone, plug-and-play **Bluetooth Mouse, Keyboard, and Touchpad controller** for PC, Mac, Linux, and tablets.

**No companion app or host-side software required!** The device connects directly through standard Bluetooth Human Interface Device (HID) protocols, recognized natively as an authentic wireless mouse and keyboard.

---

## Highlights

- 📱 **Dual-Orientation Adaptive Interface**:
  - **Vertical Touchpad Mode (Dial at Top)**: Hold it like a handheld remote or mount it vertically. The dial at the top controls smooth vertical scrolling or volume, while the elongated 640px vertical surface operates as an ultra-smooth trackpad.
  - **Horizontal Keyboard Mode (Landscape 800×480)**: Lay it flat for a comfortable, full-width QWERTY on-screen keyboard with instant touch feedback. Dial allows precision caret/cursor navigation.
- ⚡ **Sub-10ms Input Latency**: Built directly on Linux `evdev` non-blocking kernel reads and raw BlueZ L2CAP sockets (`PSM 17` Control / `PSM 19` Interrupt).
- 🎛️ **Fully Customizable via `config.json`**: Tune touch sensitivity, acceleration curve, dial speed, and button shortcuts in a simple JSON file without UI bloat.
- 🖥️ **Native Wayland HUD**: Renders a crisp, zero-dependency trackpad & status HUD directly on Car Thing's stock Weston compositor (`/run/wayland/wayland-0`) with live touch tracking, Bluetooth connection indicator, and button feedback.

---

## Hardware Feasibility & Specs

| Component | Hardware Specification | Role in HID Controller |
| :--- | :--- | :--- |
| **SoC** | Amlogic S905D2 (Quad-core Cortex-A53 @ 1.8GHz) | Real-time event loop & coordinate rotation matrix |
| **RAM / Flash** | 512MB DDR3L, 4GB eMMC | Thing Labs / DeskThing modded stock Superbird OS (Linux 4.9.113, ADB enabled) |
| **Bluetooth** | Cypress/Infineon CYW20706 (BT 5.0 BR/EDR) | BlueZ 5.49 Classic HID peripheral (`0x1124`) over L2CAP (`bluetoothd_patched`) |
| **Display** | 3.97" 480×800 IPS LCD (Weston `transform=90`) | Native Wayland SHM HUD (`scripts/hid_ui.py`) |
| **Digitizer** | Capacitive Multi-touch | Relative delta tracking & on-screen key hit detection |
| **Physical Controls** | Rotary encoder (with press), 1 back button, 4 preset buttons | Scroll wheel, volume, mouse clicks, shortcuts |
| **Power** | USB Type-C (5V) | Powered via PC port, power bank, or 5V wall adapter |

---

## Quick Architecture Diagram

```
┌────────────────────────────────────────────────────────┐
│             Spotify Car Thing (Superbird)              │
│                                                        │
│  [Touchscreen]          [Rotary Dial]    [Top Buttons] │
│ /dev/input/event3     /dev/input/event1  /dev/input/event0
│        │                      │                │       │
│        └───────────────┬──────┴────────────────┘       │
│                        ▼                               │
│              [ input/evdev_reader.py ]                 │
│                        │                               │
│                        ▼                               │
│              [ core/mode_manager.py ]                  │
│       ┌────────────────┴───────────────┐               │
│       ▼                                ▼               │
│ [Vertical Touchpad]          [Horizontal Keyboard]     │
│ (Dial at top 90° rot)        (Full 800x480 QWERTY)     │
│       │                                │               │
│       └────────────────┬───────────────┘               │
│                        ▼                               │
│               [ hid/descriptor.py ]                    │
│          HID Reports: Mouse=0x02, Kbd=0x01             │
│                        │                               │
│                        ▼                               │
│               [ hid/bt_server.py ]                     │
│         BlueZ L2CAP Sockets (PSM 17 & 19)              │
└────────────────────────┼───────────────────────────────┘
                         │ Bluetooth Classic HID
                         ▼
             [ Target PC / Mac / iPad ]
```

---

## Repository Structure

```text
├── README.md                     # Project overview and quickstart
├── config.json                   # Customizable keybindings, dial & sensitivity
├── requirements.txt              # Python requirements
├── docs/
│   ├── ARCHITECTURE.md           # Deep dive into protocol, descriptors & math
│   └── IMPLEMENTATION_STEPS.md   # Step-by-step checklist (AI vs Manual tasks)
├── scripts/
│   ├── setup.sh                  # One-line dependency & BlueZ installer
│   └── identify_inputs.py        # Diagnostic script to test hardware nodes
├── systemd/
│   ├── carthing-hid.service      # Systemd service for auto-start on boot
│   └── bluetooth.override.conf   # BlueZ override (-P input --compat)
└── src/
    └── firmware/
        ├── main.py               # Main runtime entrypoint
        ├── config_loader.py      # Reads and validates config.json
        ├── hid/
        │   ├── bt_server.py      # BlueZ D-Bus Profile & L2CAP socket server
        │   ├── descriptor.py     # HID packet builder for mouse & keyboard
        │   └── sdp_record.xml    # Service Discovery Protocol XML record
        ├── input/
        │   ├── evdev_reader.py   # Multi-device non-blocking evdev poller
        │   ├── touchpad_engine.py# Coordinate rotation, deltas, smoothing & taps
        │   └── keyboard_engine.py# Key hitboxes, modifier states & repeat
        └── ui/
            └── renderer.py       # Direct Linux Framebuffer (/dev/fb0) rendering
```

---

## 5-Minute Quickstart

### 1. Flash Thing Labs Stock ADB Image onto Car Thing
> Use the **[Thing Labs image (with ADB enabled)](https://thingify.tools/firmware/P3QZbZIDWnp5m_azQFQqP?tab=versions)**

1. Unplug the Car Thing.
2. Hold down **Preset Buttons 1 & 4** (leftmost and rightmost top buttons) while plugging the USB-C cable into your PC. Hold for 3–5 seconds, then release (the screen stays black).
3. Open [terbium.app](https://terbium.app) in Chrome/Edge, connect to `GX-CHIP` (on Windows, install the **WinUSB** driver via [Zadig](https://zadig.akeo.ie/) for `GX-CHIP` and for `superbird` when it enters fastboot), and flash the **Thing Labs modded stock ADB image**.
4. Let the Car Thing reboot normally into Linux (do **not** hold buttons on reboot).

### 2. Deploy & Run via ADB (Safe `/tmp` Execution)
Everything runs from `/tmp` in RAM so the Car Thing's read-only system partition stays 100% untouched:
```powershell
# Verify ADB connection from Windows
adb devices

# Push the patched BlueZ daemon (fixes BlueZ 5.49 discoverability segfault), UI, and controller
adb push .\scripts\bluetoothd_patched /tmp/bluetoothd_patched
adb push .\scripts\hid_ui.py /tmp/hid_ui.py
adb push .\scripts\run_hid.py /tmp/run_hid.py
adb shell "chmod +x /tmp/bluetoothd_patched"

# Launch the Bluetooth HID controller + Wayland HUD
adb shell "killall -9 python3 bluetoothd bluetoothd_patched bluetoothctl ; rm -f /var/run/sdp ; python3 /tmp/run_hid.py"
```

### 3. Pair with Your PC
1. Open **Settings → Bluetooth & devices → Add device → Bluetooth** on Windows (or Bluetooth settings on macOS/Linux).
2. Select **`Car Thing HID`**.
3. The HUD status indicator turns green (`BT CONNECTED`) and auto-reconnects on subsequent launches.
   - *(Windows tip: if you need to clear a stale pairing, run `powershell -ExecutionPolicy Bypass -File .\scripts\unpair.ps1`.)*

### 4. Controls
- **Touchscreen:** Swipe to move cursor, tap for Left Click.
- **Rotary Dial:** Turn to scroll, press for Middle Click.
- **Preset 1 / 2:** Left Click / Right Click.
- **Preset 3 / 4:** Volume Down / Volume Up.
- **Back Button:** Toggle between **Vertical (Dial at Top)** and **Horizontal (Landscape)** orientation.

---

## Documentation Links
- **[Full Architecture Specification](docs/ARCHITECTURE.md)**: Packet structures, Bluetooth SDP, and rotation matrices.
- **[Implementation Step-by-Step Guide](docs/IMPLEMENTATION_STEPS.md)**: Matrix of what is coded in this repo vs physical hardware actions.
