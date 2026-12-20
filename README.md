# Spotify Car Thing Bluetooth HID Controller

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Target: Spotify Car Thing](https://img.shields.io/badge/Hardware-Spotify%20Car%20Thing%20(Superbird)-1DB954.svg)](https://github.com/thinglabsoss)
[![Web Installer](https://img.shields.io/badge/Web%20Installer-thomasya.github.io%2Fhid--thing-2F81F7.svg)](https://thomasya.github.io/hid-thing/)

Turn your **Spotify Car Thing (Superbird)** into a driverless **Bluetooth Classic Mouse, Trackpad, and QWERTY Keyboard** for Windows, macOS, Linux, and Android.

Runs **100% natively on the Car Thing** — no host-side drivers or PC HID companion needed.

![Spotify Car Thing HID Controls & HUD Overview](docs/assets/carthing-overview.svg)

---

## Standalone vs DeskThing (Choose & Switch Anytime)

Car Thing HID supports two modes on the same **Thing Labs ADB** base image:

| Mode | Power / Connection | Multi-App Switcher | Best For |
| :--- | :--- | :--- | :--- |
| **Standalone HID** *(default)* | **5V DC power only** (no PC/USB needed) | Dedicated HID HUD | Untethered wireless trackpad & keyboard |
| **DeskThing App** ([ecosystems/deskthing/](ecosystems/deskthing/)) | **PC USB required** (DeskThing Desktop) | Yes (DeskThing apps) | Desk setups already running DeskThing |

> **Note:** In both modes, Bluetooth HID connects directly from the Car Thing to any PC or phone. DeskThing requires a PC USB connection only because DeskThing's Chromium client loads apps from DeskThing Desktop.

### Switching Between Standalone ↔ DeskThing
- **Standalone → DeskThing:**
  1. Click **Switch to DeskThing (Restore Chromium)** in the **[Web Installer](https://thomasya.github.io/hid-thing/)**, or run via ADB:
     ```powershell
     adb push .\scripts\restore_deskthing.sh /tmp/restore_deskthing.sh ; adb shell "chmod +x /tmp/restore_deskthing.sh && /tmp/restore_deskthing.sh && sync && reboot"
     ```
     *(If you previously installed Standalone `<= v0.0.5`, re-flash the Thing Labs ADB image once via [terbium.app](https://terbium.app) to restore Chromium. Newer installs keep Chromium on disk so switching needs no reflash.)*
  2. In **DeskThing Desktop**, push/configure the DeskThing Client, then go to **Downloads → Apps → Add Repository**, paste `https://github.com/thomasya/hid-thing`, and click **Download** (or upload `carthing-hid-deskthing-<version>.zip` from [Releases](https://github.com/thomasya/hid-thing/releases)).
- **DeskThing → Standalone:**
  - Close DeskThing Desktop, then click **Install / Update Standalone HID** in the **[Web Installer](https://thomasya.github.io/hid-thing/)** or run `powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1`.
- **Check Active Mode:** Run `adb shell "supervisorctl status"` — `carthing-hid RUNNING` = **Standalone**; `chromium RUNNING` = **DeskThing**.

---

## Features

- **3-Mode Cycle:** Vertical Trackpad (Dial at Top), Horizontal Trackpad (Landscape), and Horizontal QWERTY Keyboard (`123` symbols, `↑ ↓ ← →` arrows, one-shot & double-tap latched `SHIFT`, sticky `CTRL`/`ALT`/`WIN`).
- **2-Finger Multi-Touch Gestures:** Scroll, tap for Right-Click, and pinch-to-zoom (`Ctrl + Scroll`).
- **On-Screen Bluetooth Switcher:** Tap **`BT Devices`** (bottom-right) to view paired hosts, switch/connect, disconnect, or forget devices.
- **Visual Configurator & Web Installer:** Customize modes, sensitivity, and button shortcuts in Chrome/Edge at **[thomasya.github.io/hid-thing](https://thomasya.github.io/hid-thing/)**.

---

## Quickstart

### Prerequisites
- USB-C **data** cable, **Chrome or Edge** (for WebUSB), and **Zadig** on Windows ([zadig.akeo.ie](https://zadig.akeo.ie/) — WinUSB driver for `GX-CHIP` and `superbird` during flashing).
- **ADB** (`Android Platform Tools`) is only needed for CLI install; the browser Web Installer needs no local tools.

### 1. Flash Thing Labs Stock ADB Image (One-Time)
1. Unplug the Car Thing, hold **Preset 1 & 4**, and plug into your PC for 3–5s (screen stays black).
2. Open [terbium.app](https://terbium.app) in Chrome/Edge, connect to `GX-CHIP`, and flash the [**Thing Labs modded stock ADB image**](https://thingify.tools/firmware/P3QZbZIDWnp5m_azQFQqP?tab=versions).
3. Let it reboot normally into Linux (~15s).

### 2. Install Standalone or DeskThing
- **Standalone (Web Installer — recommended):** Open **[thomasya.github.io/hid-thing](https://thomasya.github.io/hid-thing/)**, click **Connect Car Thing**, and click **Install / Update Standalone HID**.
- **Standalone (CLI):** Run `powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1`.
- **DeskThing App:** Configure the DeskThing Client in DeskThing Desktop, then add `https://github.com/thomasya/hid-thing` under **Downloads → Apps → Add Repository** (or upload `carthing-hid-deskthing-<version>.zip` from Releases; see [ecosystems/deskthing/README.md](ecosystems/deskthing/README.md)).

### 3. Pair via Bluetooth
Open Bluetooth settings on your PC, Mac, Linux machine, or Android phone and select **`Car Thing HID`**. Once paired, it auto-reconnects on boot. *(Tested on Windows 10 and Android 17.)*

---

## Controls

- **Mode Cycle:** Physical **Back** button (Standalone) or on-screen **`BACK`/`MODE`** pill on the right strip (Standalone & DeskThing; in DeskThing, physical Back opens DeskThing's Apps List).
- **5th Side Button (`ESC`):** Sends `ESC` on PC/Mac/Linux or Android `Back` (`AC Back`) on phones automatically.
- **Trackpad (Vertical & Horizontal):**
  - **1-Finger:** Move / Tap Left-Click; hold **Preset 1 (`LCLK`)** + swipe to drag-select.
  - **2-Finger:** Swipe Scroll / Tap Right-Click / Pinch Zoom.
  - **Dial / Presets:** Scroll & Middle-Click / `LCLK`, `RCLK`, `VOL-`, `VOL+`.
- **Horizontal Keyboard:**
  - **Touchscreen:** QWERTY, `123`, arrows, `SHIFT` (tap = one-shot, double-tap = latch), sticky `CTRL`/`ALT`/`WIN`.
  - **Dial / Presets:** `←`/`→` arrows (selects text with latched `SHIFT`) & `Enter` / `COPY`, `PASTE` (`UNDO`/`REDO` with Shift), `VOL-`, `VOL+`.

---

## Configuration (`config.json`)

Edit visually at **[thomasya.github.io/hid-thing](https://thomasya.github.io/hid-thing/)** or edit [config.json](config.json) to customize `device_name`, enabled `modes`, `touchpad` sensitivity/gestures, and per-mode `buttons` (see [docs/CONFIGURATION.md](docs/CONFIGURATION.md)).

Push manual edits via ADB:
```powershell
adb push .\config.json /var/lib/carthing-hid/config.json ; adb shell "sync && supervisorctl restart carthing-hid"
```

---

## Roadmap
- [ ] **Android UX:** Home shortcut and swipe navigation gestures.
- [ ] **Multi-Language Keyboard Layouts:** Pluggable keyboard layout definitions.
- See [plan.md](plan.md) for parked/future ecosystem plans.

---

## Documentation
- **[Configuration Guide](docs/CONFIGURATION.md)** — Full `config.json` & key action reference.
- **[Architecture](docs/ARCHITECTURE.md)** — Package layout, hardware nodes, HID descriptors & transforms.
- **[Setup & Dev Guide](docs/IMPLEMENTATION_STEPS.md)** — Flashing, CLI setup, lint/test & release steps.
- **[DeskThing App](ecosystems/deskthing/README.md)** — DeskThing packaging & local preview.
- **[Changelog](CHANGELOG.md)** — Release history.
