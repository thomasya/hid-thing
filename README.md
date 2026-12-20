# Spotify Car Thing Bluetooth HID Controller

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Target: Spotify Car Thing](https://img.shields.io/badge/Hardware-Spotify%20Car%20Thing%20(Superbird)-1DB954.svg)](https://github.com/thinglabsoss)
[![Python: 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![Web Installer](https://img.shields.io/badge/Web%20Installer-thomasya.github.io%2Fhid--thing-2F81F7.svg)](https://thomasya.github.io/hid-thing/)

Transform your discontinued **Spotify Car Thing (Superbird)** into a standalone, plug-and-play **Bluetooth Mouse, Trackpad, and Keyboard controller** for Windows, macOS, Linux, and Android.

**No companion app, host-side driver, or PC/ADB tether required after install!** Once flashed, plug it into any 5V USB power source and it boots straight into the native HID HUD and auto-reconnects to your paired devices.

![Spotify Car Thing HID Controls & HUD Overview](docs/assets/carthing-overview.svg)

---

## Highlights

- **3-Mode Cycle (Back Button)**:
  1. **Vertical Trackpad (Dial at Top)** — Hold it vertically like a handheld remote; dial scrolls, elongated touch surface tracks the cursor.
  2. **Horizontal Trackpad (Landscape)** — Same clean HUD chrome with rotated touch area for wide desktop swiping.
  3. **Horizontal QWERTY Keyboard** — Full-width 800×480 on-screen keyboard with `123` symbols, `↑ ↓ ← →` arrow keys, double-tap latched `SHIFT`, sticky `CTRL`/`ALT`/`WIN` modifiers, and `COPY`/`PASTE` (`UNDO`/`REDO` with Shift) hardware shortcuts.
- **2-Finger Multi-Touch Gestures**: Two-finger scroll, two-finger tap for Right Click, and two-finger pinch-to-zoom (`Ctrl + Scroll`).
- **On-Screen Bluetooth Device Switcher**: Tap `BT Devices` on the HUD to view all paired PCs and phones, switch hosts with one tap, disconnect, or forget devices.
- **Native Wayland + Cairo HUD**: Zero-dependency Python controller rendering directly onto Car Thing's stock Weston compositor (`/run/wayland/wayland-0`) via `libcairo.so.2` (`DejaVu Sans`), showing live touch indicators, connected host name, inline button highlights, and a `BT Devices` picker button.

---

## Hardware Specs

| Component | Hardware Specification | Role in HID Controller |
| :--- | :--- | :--- |
| **SoC** | Amlogic S905D2 (Quad-core Cortex-A53 @ 1.8GHz) | Real-time 200Hz input loop & Cairo HUD rendering |
| **RAM / Flash** | 512MB DDR3L, 4GB eMMC (A/B slots) | Thing Labs modded stock Superbird OS (Linux 4.9.113, ADB enabled) |
| **Bluetooth** | Cypress/Infineon CYW20706 (BT 5.0 BR/EDR) | BlueZ 5.49 Classic HID (`0x1124`) over L2CAP (`PSM 17` & `19`) |
| **Display** | 3.97" 480×800 IPS LCD (Weston `transform=90`) | Native Wayland SHM + Cairo HUD (`src/carthing_hid/ui/`) |
| **Digitizer** | Capacitive 2-Finger Multi-Touch (`tlsc6x_dbg`) | Relative cursor tracking, 2-finger gestures & keyboard hit detection |
| **Physical Controls** | Rotary dial (with press), Back button, 4 top preset buttons, 5th side button | Scroll/arrows, clicks, volume, copy/paste/undo/redo, Esc/Back |
| **Power** | USB Type-C (5V) | Any PC port, power bank, or 5V wall adapter |

---

## Architecture Overview

```
┌────────────────────────────────────────────────────────┐
│             Spotify Car Thing (Superbird)              │
│                                                        │
│  [Touchscreen]          [Rotary Dial]      [Buttons]   │
│ /dev/input/event3     /dev/input/event1  /dev/input/event0
│        │                      │                │       │
│        └───────────────┬──────┴────────────────┘       │
│                        ▼                               │
│               [ scripts/run_hid.py ]                   │
│   • 200Hz evdev parser (32-bit ARM input_event)        │
│   • Vertical Pad / Horizontal Pad / Keyboard modes     │
│   • 2-finger gesture engine (scroll, pinch, R-click)   │
│   • Stock BlueZ 5.49 + SDP HID + PTY pairing agent     │
│   • L2CAP HID Server (PSM 17 Control / 19 Interrupt)   │
│        │                                       │       │
│        ▼                                       ▼       │
│  [ carthing_hid/ui/ ]                Bluetooth Classic │
│ Wayland SHM + Cairo HUD               HID (Mouse/Kbd)  │
└────────────────────────────────────────────────┼────────┘
                                                 ▼
                                [ Windows / macOS / Linux / Android ]
```

---

## Repository Structure

```text
├── README.md                        # Project overview, quickstart & controls
├── CHANGELOG.md                     # Release history
├── config.json                      # User configuration (modes, sensitivity, button mappings)
├── pyproject.toml                   # Ruff lint & format configuration
├── .github/workflows/
│   ├── ci.yml                       # Auto-format & Python lint on push / PR
│   ├── pages.yml                    # Builds & deploys static Web Installer to GitHub Pages
│   └── release.yml                  # Version-stamped GitHub Release bundler
├── web/
│   ├── index.html                   # WebUSB/WebADB Installer & Visual Configurator
│   ├── style.css                    # Dark HUD-matched stylesheet
│   └── app.js                       # Client-side Tango WebADB client & config editor
├── docs/
│   ├── assets/
│   │   └── carthing-overview.svg    # Rendered HUD & physical controls diagram
│   ├── ARCHITECTURE.md              # Protocol, HID descriptors & coordinate math
│   ├── CONFIGURATION.md             # Full config.json guide & supported key actions
│   └── IMPLEMENTATION_STEPS.md      # Hardware setup & implementation checklist
├── src/
│   └── carthing_hid/
│       ├── __init__.py              # Package version (APP_VERSION)
│       ├── config.py                # JSON config loader, mode selection & action parser
│       ├── constants.py             # Device nodes, evdev, Bluetooth & HID constants
│       ├── bluetooth.py             # Stock BlueZ 5.49, SDP, agent, L2CAP & HID reports
│       ├── keyboard.py              # QWERTY/123 layout, hitboxes & modifier state machine
│       ├── touch.py                 # Single-finger & 2-finger gesture engine
│       ├── controller.py            # Evdev loop, buttons, dial, mode & IPC coordinator
│       └── ui/
│           ├── base.py              # UIAdapter interface & HeadlessUI
│           ├── cairo_canvas.py      # Color palette, libcairo bindings & primitives
│           ├── wayland.py           # Wayland SHM client & 30fps render loop
│           ├── views.py             # Trackpad, Keyboard & BT Picker HUD renderers
│           └── ipc_bridge.py        # Localhost WebSocket & Unix socket IPC bridge
├── scripts/
│   ├── run_hid.py                   # Entrypoint for CarThingHID
│   ├── install_standalone.ps1       # One-command Windows standalone installer (A/B slots)
│   ├── remove_spotify.sh            # Disables stock Spotify/Chromium services (keeps Chromium on disk)
│   └── restore_deskthing.sh         # Switches Standalone back to DeskThing-ready Chromium mode
├── ecosystems/
│   ├── deskthing/                   # DeskThing v0.11 app (HTML5 client HUD + thin ADB bootstrapper)
│   └── llizardos/                   # llizardOS C/Raylib Salamander plugin (hid_thing.so + Unix IPC)
└── tests/                           # Unit & regression test suite
```

---

## 5-Minute Quickstart

### Prerequisites
- **USB-C Data Cable** (not a charge-only cable) to connect the Car Thing to your PC during setup.
- **Chrome or Edge** (WebUSB-capable browser) for flashing via [terbium.app](https://terbium.app).
- **Zadig (Windows only)** — [zadig.akeo.ie](https://zadig.akeo.ie/) to install the `WinUSB` driver for `GX-CHIP` and `superbird` during flashing.
- **ADB (`Android Platform Tools`)** installed and available in your `PATH` (for pushing files to the Car Thing).
- **PowerShell (Windows)** to run `scripts/install_standalone.ps1` *(macOS/Linux users can run the same `adb push`/`adb shell` steps directly)*.
- *(Note: **Python is not required on your PC** to install or use the controller — Python 3 is already preinstalled on the Thing Labs Car Thing image. Python 3.9+ and `ruff` are only needed if you develop or lint locally.)*

### 1. Flash Thing Labs Stock ADB Image onto Car Thing

1. Unplug the Car Thing.
2. Hold down **Preset Buttons 1 & 4** (leftmost and rightmost top buttons) while plugging the USB-C cable into your PC. Hold for 3–5 seconds, then release (the screen stays black).
3. Open [terbium.app](https://terbium.app) in Chrome/Edge, connect to `GX-CHIP` (on Windows, install the **WinUSB** driver via [Zadig](https://zadig.akeo.ie/) for `GX-CHIP` and for `superbird` when it enters fastboot), and flash the [**Thing Labs modded stock ADB image**](https://thingify.tools/firmware/P3QZbZIDWnp5m_azQFQqP?tab=versions).
4. Let the Car Thing reboot normally into Linux (do **not** hold buttons on reboot).

### 2. Install Standalone & Remove Stock Spotify
**Option A — Browser Web Installer (Chrome / Edge, no ADB install needed):**
Open the **[Web Installer & Visual Configurator](https://thomasya.github.io/hid-thing/)** (`https://thomasya.github.io/hid-thing/`), click **Connect Car Thing**, customize your modes/buttons, and click **Install / Update Standalone HID**.

**Option B — PowerShell CLI (One Command):**
Plug the Car Thing into your PC via USB-C, wait ~15s for it to boot, and run:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1
```
This script automatically:
- Installs [scripts/run_hid.py](scripts/run_hid.py), the [src/carthing_hid/](src/carthing_hid/) package, and [config.json](config.json) persistently in `/var/lib/carthing-hid/` (on the shared RW `/dev/settings` partition).
- Runs [scripts/remove_spotify.sh](scripts/remove_spotify.sh) to disable stock Spotify (`qt-superbird-app`, `chromium`, `swupdate`) in `/etc/supervisord.conf` across **both** A/B rootfs slots (leaving `/usr/bin/chromium-browser` on disk so you can switch back to DeskThing anytime without reflashing) and remounts `/` read-only.
- Installs `/etc/supervisor.d/carthing-hid.conf` on both A/B slots and reboots straight into the HID HUD using stock BlueZ 5.49.

*(If you only want to disable stock Spotify on a freshly flashed Car Thing without installing the HID controller, push and run `scripts/remove_spotify.sh` via ADB.)*

### Switching Between Standalone HID & DeskThing

| Mode / Ecosystem | Works on DC Power Only (No PC)? | Multi-App Switcher on Device? |
|---|---|---|
| **Standalone HID** (default) | **Yes — 100% untethered** | No (dedicated HID controller) |
| **DeskThing App** ([ecosystems/deskthing/](ecosystems/deskthing/)) | **No** (requires PC running DeskThing Desktop over USB) | Yes (DeskThing web apps) |
| **llizardOS Plugin** ([ecosystems/llizardos/](ecosystems/llizardos/)) | **Yes — 100% untethered** | Yes (native on-device launcher) |

| How to Check Active Mode | Standalone Mode | DeskThing Mode |
|---|---|---|
| **Car Thing screen** | Boots directly into the native Wayland Car Thing HID HUD | Boots into DeskThing's Chromium UI, where you open **Car Thing HID** as an app |
| **`adb shell "supervisorctl status"`** | `carthing-hid RUNNING` (no `chromium`) | `chromium RUNNING` (no `carthing-hid`) |

> **Why DeskThing needs a PC connection:** DeskThing's on-device Chromium client connects back to **DeskThing Desktop** over USB (`adb reverse`) to serve apps, settings, and app switching. Even though our Car Thing HID Bluetooth radio talks directly to any PC or phone, DeskThing itself requires the PC server to load apps — use **Standalone HID** if you want DC-power-only, completely untethered wireless operation.

- **Standalone → DeskThing:**
  1. Either click **Switch to DeskThing (Restore Chromium)** in the [Web Installer](https://thomasya.github.io/hid-thing/), or run via ADB:
     ```powershell
     adb push .\scripts\restore_deskthing.sh /tmp/restore_deskthing.sh ; adb shell "chmod +x /tmp/restore_deskthing.sh && /tmp/restore_deskthing.sh && sync && reboot"
     ```
  2. *(One-time note for older installs `<= v0.0.5`:)* Older versions of `remove_spotify.sh` deleted `/usr/bin/chromium-browser` from flash. If `restore_deskthing.sh` reports `/usr/bin/chromium-browser/chrome` is missing, re-flash the **Thing Labs modded stock ADB image** once via [terbium.app](https://terbium.app) (Step 1 above) to restore Chromium. Newer installs keep Chromium on disk so switching needs no reflash.
  3. Open **DeskThing Desktop**, push/configure the DeskThing client onto the Car Thing, and upload `hid-thing-deskthing-<version>.zip` (from Releases or built via `python .\ecosystems\deskthing\build_zip.py`). See [ecosystems/deskthing/README.md](ecosystems/deskthing/README.md) for details.
- **DeskThing → Standalone:**
  - Close DeskThing Desktop, then click **Install / Update Standalone HID** in the [Web Installer](https://thomasya.github.io/hid-thing/) or run `powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1`.
- **Known Issues (DeskThing):**
  - The `BT Devices` UI conflicts/overlaps with DeskThing's on-screen button.
  - The physical **Back** button conflicts with DeskThing's own Back/app-tray action.

### 3. Pair with Your Host (PC / Mac / Linux / Android)
*Tested on Windows 10 and Android 17.*
1. Open Bluetooth settings on your device and select **`Car Thing HID`**.
2. Once paired, the HUD turns green (`BT Connected` + host name) and auto-reconnects on future boots.
3. To switch hosts, disconnect, or forget a device, tap **`BT Devices`** beside the Bluetooth status on the HUD to open the Bluetooth Device Selection Page.

---

## Controls and Tips

- **Back Button (or on-screen `BACK` pill):** Cycle through enabled modes (default: **Vertical Trackpad → Horizontal Trackpad → Horizontal Keyboard**), or return from `BT Devices`.
- **5th Side Button (`ESC`):** Sends `ESC` on PC/Mac/Linux or system `Back` (`AC Back`) on Android phones.
- **Trackpad Modes (Vertical & Horizontal):**
  - **1-Finger Swipe / Tap:** Move cursor / Left Click (touch dot flashes blue).
  - **2-Finger Swipe / Tap / Pinch:** Scroll / Right Click / Zoom (`Ctrl + Scroll`).
  - **Rotary Dial:** Turn to scroll, press for Middle Click.
  - **Preset 1 / 2 / 3 / 4:** `LCLK` (holdable for drag-select) / `RCLK` (holdable) / `VOL-` / `VOL+`.
- **Horizontal Keyboard Mode:**
  - **Touchscreen:** Full QWERTY + `123` symbols + `↑ ↓ ← →` arrows + `SHIFT` (single tap = one-shot, double tap = latched) + sticky `CTRL` / `ALT` / `WIN`.
  - **Rotary Dial:** Left / Right arrow keys (works with latched `SHIFT` to select text), press for `Enter`.
  - **Preset 1 / 2 / 3 / 4:** `COPY` / `PASTE` (or `UNDO` / `REDO` when `SHIFT` is active) / `VOL-` / `VOL+`.

- **Hold-to-Drag Selection**: Hold `LCLK` (Preset 1) while swiping the trackpad to highlight text or drag windows; in Keyboard mode, latch `SHIFT` (double-tap) and turn the dial or tap arrows to select text.
- **Smart 5th Side Button**: Automatically detects whether the connected host is a PC (`ESC`) or a phone (`Android Back` via Consumer `AC Back`) from its Bluetooth device class.

---

## Configuration (`config.json`)

Edit [config.json](config.json) (deployed to `/var/lib/carthing-hid/config.json`) — or configure it visually in Chrome/Edge at **[https://thomasya.github.io/hid-thing/](https://thomasya.github.io/hid-thing/)** — to customize:
- **`modes`**: Enable or disable each mode with `true` / `false` (`"vertical_touchpad"`, `"horizontal_touchpad"`, `"keyboard"`). The first enabled mode is the startup mode, and the Back button cycles through enabled modes in order.
- **`touchpad`**: Adjust `sensitivity_x`, `sensitivity_y`, `deadzone_px`, `reverse_dial_scroll`, `pinch_step_px`, and `scroll_step_px`.
- **`buttons`**: Remap `preset1`–`preset4`, `side`, and `dial_press` separately for `trackpad` and `keyboard` modes (including `shift_label`/`shift_action`). Supports mouse buttons, media/consumer keys, `f1`–`f24`, key chords (`ctrl+shift+t`, `win+shift+s`), and raw `key:0xNN` / `consumer:0xNNNN` codes — see **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** for the full list and examples.
- **`device_name`**: Customize the Bluetooth display name (default `"Car Thing HID"`).

After editing `config.json` on your PC, push it and restart the service:
```powershell
adb push .\config.json /var/lib/carthing-hid/config.json ; adb shell "sync && supervisorctl restart carthing-hid"
```

---

## TODO

- [ ] **Improve Android UX:** Add Android-friendly shortcuts such as Home and left/right swipe navigation gestures.
- [x] **Car Thing Ecosystem Packaging:** Packaged for both DeskThing ([ecosystems/deskthing/](ecosystems/deskthing/)) and llizardOS ([ecosystems/llizardos/](ecosystems/llizardos/)) sharing the `src/carthing_hid/` core (see [plan.md](plan.md)).
- [ ] Architecture to support more keyboard language and layout

---

## Documentation
- **[Configuration Guide](docs/CONFIGURATION.md)**: Full `config.json` reference, supported keys/actions, and examples.
- **[Architecture Specification](docs/ARCHITECTURE.md)**: Protocol details, HID descriptors, and coordinate transforms.
- **[Implementation Guide](docs/IMPLEMENTATION_STEPS.md)**: Hardware bring-up checklist and notes.
