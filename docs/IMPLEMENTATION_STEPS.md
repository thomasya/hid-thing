# Setup & Implementation Guide

Short reference for flashing, installing, customizing, and maintaining Car Thing HID.

---

## 1. Flash Thing Labs ADB Firmware (One-Time)

1. Unplug the Car Thing, hold **Preset 1 + Preset 4**, and plug into your PC with a USB-C data cable for 3–5 seconds (screen stays black).
2. On Windows, use [Zadig](https://zadig.akeo.ie/) to install the **WinUSB** driver for `GX-CHIP` (and `superbird` when prompted in fastboot).
3. Flash the [Thing Labs modded stock ADB image](https://thingify.tools/firmware/P3QZbZIDWnp5m_azQFQqP?tab=versions) via [terbium.app](https://terbium.app) in Chrome or Edge.
4. Let it reboot normally into Linux (~15s) and verify `adb devices` shows your Car Thing.

---

## 2. Standalone Installation

Run from the repository root on Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1
```

What the installer does:
1. Pushes `scripts/run_hid.py`, `src/carthing_hid/`, and `config.json` to `/var/lib/carthing-hid/` (persistent RW partition).
2. Runs `scripts/remove_spotify.sh` to strip stock Spotify (`qt-superbird-app`, `chromium`, `swupdate`) across **both** A/B rootfs slots (`mmcblk0p14` & `mmcblk0p15`).
3. Installs `/etc/supervisor.d/carthing-hid.conf` on both A/B slots, remounts `/` read-only, and reboots straight into the HID HUD.

After install, the Car Thing runs standalone on any 5V USB power source without a PC or ADB.

---

## 3. Pairing & Switching Hosts

1. Open Bluetooth settings on your PC, Mac, Linux machine, or Android phone and pair **`Car Thing HID`**.
2. To switch between paired hosts, disconnect, or forget a device, tap **`BT Devices`** on the HUD.

---

## 4. Customizing `config.json`

Edit `config.json` to toggle modes (`vertical_touchpad`, `horizontal_touchpad`, `keyboard`), tune touchpad/dial sensitivity, or remap hardware buttons, then push and restart:

```powershell
adb push .\config.json /var/lib/carthing-hid/config.json
adb shell "sync && supervisorctl restart carthing-hid"
```

---

## 5. Development & Releases

- **Format, Lint & Test locally:**
  ```powershell
  python -m ruff format src/ scripts/ tests/
  python -m ruff check src/ scripts/ tests/
  python -m compileall -q src/ scripts/ tests/
  python -m unittest discover -s tests -v
  ```
- **CI (`.github/workflows/ci.yml`):** Auto-formats on push, checks formatting on PRs, and runs `ruff check`, `compileall`, and the `unittest` suite.
- **Release (`.github/workflows/release.yml`):** Push a `v*` tag (e.g. `v0.0.4`) or trigger via GitHub Actions `workflow_dispatch` to stamp `APP_VERSION` in `src/carthing_hid/__init__.py` and `web/index.html`, bundle `hid-thing-<version>.zip`, and publish a GitHub Release.
