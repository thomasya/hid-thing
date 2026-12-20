# Setup & Development Guide

Concise reference for flashing, installing, switching modes, testing, and releasing **Car Thing HID**.

---

## 1. Flash Thing Labs ADB Firmware (One-Time)

1. Unplug the Car Thing, hold **Preset 1 + Preset 4**, and plug into your PC with a USB-C data cable for 3–5s (screen stays black).
2. On Windows, install the **WinUSB** driver via [Zadig](https://zadig.akeo.ie/) for `GX-CHIP` and `superbird`.
3. Flash the [Thing Labs modded stock ADB image](https://thingify.tools/firmware/P3QZbZIDWnp5m_azQFQqP?tab=versions) via [terbium.app](https://terbium.app) in Chrome/Edge.
4. Let it reboot normally into Linux (~15s).

---

## 2. Install & Switch Modes

- **Standalone (Web Installer):** Open [thomasya.github.io/hid-thing](https://thomasya.github.io/hid-thing/) → **Connect Car Thing** → **Install / Update Standalone HID**.
- **Standalone (CLI):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1
  ```
  Installs `/var/lib/carthing-hid/`, runs `scripts/remove_spotify.sh` across both A/B slots (disables Spotify/Chromium services while keeping `/usr/bin/chromium-browser` on disk), installs `/etc/supervisor.d/carthing-hid.conf`, and reboots.
- **Switch Standalone → DeskThing:** Click **Switch to DeskThing (Restore Chromium)** in the Web Installer (or push & run `scripts/restore_deskthing.sh` via ADB), reboot, configure the DeskThing Client in DeskThing Desktop, and upload `hid-thing-deskthing-<version>.zip`.
- **Switch DeskThing → Standalone:** Close DeskThing Desktop and run the Standalone install above.

---

## 3. Local Development, Testing & Releases

```powershell
python -m ruff format src/ scripts/ tests/ ecosystems/
python -m ruff check src/ scripts/ tests/ ecosystems/
python -m compileall -q src/ scripts/ tests/ ecosystems/
node --check .\ecosystems\deskthing\server\index.js
node --check .\ecosystems\deskthing\client\app.js
node --check .\web\app.js
python -m unittest discover -s tests -v
python .\ecosystems\deskthing\build_zip.py
```

- **CI (`.github/workflows/ci.yml`):** Formats Python on push, checks formatting on PRs, verifies Python & JS syntax, and runs the full `unittest` suite (including DeskThing Node `Worker` tests).
- **Pages (`.github/workflows/pages.yml`):** Auto-deploys `web/` + payload manifest to `https://thomasya.github.io/hid-thing/`.
- **Release (`.github/workflows/release.yml`):** Push a `v*` tag (or trigger `workflow_dispatch`) to stamp versions (`src/carthing_hid/__init__.py`, `web/index.html`, `ecosystems/deskthing/manifest.json`), run all checks/tests, and publish `hid-thing-<version>.zip` (Standalone) and `hid-thing-deskthing-<version>.zip` (DeskThing).
