# Changelog

All notable changes to this project are documented in this file.

## v0.0.9
- **Smoother DeskThing 2-Finger Gestures:** Moved `IPCBridge` broadcasts (`src/carthing_hid/ui/ipc_bridge.py`) off the `evdev` touch thread into an async ~25 FPS throttled background loop (with instant delivery for discrete events & `TCP_NODELAY`), batched DeskThing HUD updates in `ecosystems/deskthing/client/app.js` with `requestAnimationFrame` + GPU-composited `translate3d` touch dots, and relaxed the 2-finger slot timeout (`0.22s`) in `src/carthing_hid/touch.py`.
- **DeskThing Reconnect Watchdog:** Added a 10-second `_ensureRunning()` watchdog to `ecosystems/deskthing/server/index.js` so unplugging/replugging or rebooting the Car Thing while DeskThing Desktop stays open automatically re-launches the on-device HID daemon and restores Bluetooth discoverability.
- **DeskThing App Icon:** Replaced `ecosystems/deskthing/icon.svg` with a clean monochrome Keyboard + Mouse Pointer `currentColor` icon matching DeskThing's native white store & client icon style.

## v0.0.8
- **DeskThing Direct Repository Download (`latest.json`):** Updated `ecosystems/deskthing/build_zip.py` and `.github/workflows/release.yml` to output `carthing-hid-deskthing-<version>.zip` and DeskThing v0.11 `latest.json` metadata (with `sha512` hash, base64 SVG icon, and GitHub Release `updateUrl`) so users can install and auto-update directly via **DeskThing Desktop → Downloads → Apps → Add Repository (`https://github.com/thomasya/hid-thing`)**.

## v0.0.7
- **DeskThing Back Button & Touch Fixes:** Added `--ignore-back-btn` (enabled automatically by `ecosystems/deskthing/server/index.js`) so DeskThing owns the physical Back button cleanly while the on-screen `MODE` pill switches HID modes, and deduplicated on-device touch events via `evdev_enabled` so taps never double-fire in DeskThing.
- **Unified Bottom-Right `BT Devices` Layout:** Moved `BT Devices` (and `Refresh`/`Done` in BT Menu) to the bottom-right (`x=610..714`) across both Standalone and DeskThing, eliminating overlap with DeskThing's bottom-left overlay button and aligning the right strip pixel-for-pixel.
- **Web Installer UI Polish (`web/`):** Reorganized Device & Installer actions into a balanced 2 + 3 card grid highlighting **Install / Update Standalone HID** and **Switch to DeskThing (Restore Chromium)** side-by-side with improved contrast and header pill alignment.
- **Streamlined Documentation:** Trimmed `README.md`, `plan.md`, and `docs/` to latest status, highlighting Standalone vs DeskThing selection and one-click switching.

## v0.0.6
- **DeskThing App (`ecosystems/deskthing/`):** Packaged Car Thing HID as an installable DeskThing v0.11 app (`hid-thing-deskthing-v0.0.6.zip`) where 100% of Bluetooth Classic HID, 2-finger gestures, and keyboard logic run natively on the Car Thing (`--ui ws-ipc --port 8766`), with a zero-build Chrome 69-compatible HTML5/CSS/JS HUD (`client/`) and a zero-dependency Node.js ES Module `worker_threads` ADB bootstrapper (`server/index.js`).
- **Reliable BlueZ JustWorks Pairing (`bluetooth.py`):** Switched pairing agent startup to `bluetoothctl --agent NoInputNoOutput` and wait for `"Agent registered"` before sending `default-agent`, fixing a D-Bus startup race under DeskThing load that caused Windows PIN failures. Also stops stock `supervisord` `bluetoothd` cleanly before launching user-space HID mode.
- **Reversible Standalone ↔ DeskThing Switching:** Updated `scripts/remove_spotify.sh` to disable Spotify/Chromium services without deleting `/usr/bin/chromium-browser` (and support `/dev/system_a` & `/dev/system_b`), added `scripts/restore_deskthing.sh`, and added a one-click **Switch to DeskThing (Restore Chromium)** button + guide to the Web Installer (`web/`) and `README.md`.
- **Expanded DeskThing Tests & CI/Release Pipelines:** Added 7 DeskThing tests (manifest, zip build, `kbd_keys` IPC snapshot, Chrome 69 JS/CSS guard, HTML DOM ID check, switch scripts, and Node `Worker` lifecycle) bringing the suite to 31 tests, and added Node.js checks + automated DeskThing `.zip` building/version stamping to `.github/workflows/{ci,release}.yml`.

## v0.0.5
- **Standard `src/` Package Layout:** Moved `scripts/carthing_hid/` to `src/carthing_hid/` and updated `scripts/run_hid.py`, `scripts/install_standalone.ps1`, CI, Pages, Release workflows, and docs.
- **Pluggable UI & Local IPC Bridge:** Added `UIAdapter` (`src/carthing_hid/ui/base.py`), `HeadlessUI`, and a zero-dependency localhost WebSocket & Unix socket `IPCBridge` (`src/carthing_hid/ui/ipc_bridge.py`) with CLI flags (`--ui wayland|ws-ipc|sock|headless`, `--port`, `--sock`, `--no-evdev`, `--keep-bluez`).
- **Pause/Resume & External Input Injection:** Added `pause()`/`resume()`, live `apply_config()`, and `inject_touch`/`inject_dial`/`inject_button` hooks to `CarThingHID` while keeping Standalone (`--ui wayland`) unchanged.
- **Automated Regression Test Suite (`tests/`):** Added 24 unit and integration tests covering config/action parsing, keyboard layout & Shift-latch, 1- and 2-finger touch gestures, SDP/HID binary packets, control channel handshakes, HUD views, and live RFC 6455 WebSocket IPC — wired into CI and Release pipelines.

## v0.0.4
- **Web Installer & Visual Configurator (`web/` + GitHub Pages):** Added a zero-dependency native WebUSB ADB static web app ([thomasya.github.io/hid-thing](https://thomasya.github.io/hid-thing/), deployed automatically via `.github/workflows/pages.yml`) with first-time Thing Labs flashing instructions, auto-reconnect, one-click standalone install/update, Spotify removal, and live visual `config.json` editing in Chrome/Edge.
- **Annotated Hardware & HUD Render:** Added stacked Trackpad & Keyboard Car Thing vector diagram ([docs/assets/carthing-overview.svg](docs/assets/carthing-overview.svg)) to `README.md` with full button and dial callouts.

## v0.0.3
- **User Configuration (`config.json`):** Added zero-dependency JSON configuration for `device_name`, boolean `modes` selection (`vertical_touchpad`, `horizontal_touchpad`, `keyboard`), `touchpad` sensitivity/deadzone/scroll/pinch tuning, and per-mode custom `buttons` mappings (with `shift_label` / `shift_action` support).
- **Expanded Custom Key & Consumer Actions:** Added support for `f1`–`f24`, numpad keys, extended navigation/symbol keys, right-side modifiers, expanded media/system consumer actions (`brightness_up`/`down`, `play_pause`, `mute`, `ac_home`, `ac_back`, etc.), and raw hex escape hatches (`key:0xNN`, `consumer:0xNNNN`).
- **On-Screen Bluetooth Device Selection Page:** Added a dedicated `BT Devices` picker accessible from the bottom bar to view paired PCs/phones, switch/connect to a specific host, disconnect (without cooldown), or forget devices.
- **Unified 3-Mode HUD Layout:** Aligned Vertical Trackpad, Horizontal Trackpad, and Keyboard onto a shared 800×480 layout component (top button strip, right dial/back bar clear of the dial bezel, and shared bottom BT status bar).
- **Stock BlueZ 5.49 (No Binary Patching):** Switched to `ControllerMode = dual` with `btmgmt sc on` and `btmgmt advertising off`, eliminating the BlueZ binary patcher while keeping reliable Windows (`Type=7` SC) and Android auto-reconnect.
- **Modular Codebase & Docs:** Refactored `run_hid.py` and `hid_ui.py` into `scripts/carthing_hid/`, added [docs/CONFIGURATION.md](docs/CONFIGURATION.md), and condensed [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/IMPLEMENTATION_STEPS.md](docs/IMPLEMENTATION_STEPS.md).

## v0.0.2
- Made `Back: Trackpad` clickable in the keyboard bottom strip and removed the duplicate top-right `Trackpad` button.
- Proofread `README.md` and updated `.gitignore` for Ruff cache hygiene.

## v0.0.1
- Initial standalone Bluetooth Classic HID release for Spotify Car Thing (Superbird).
- 3-mode Back cycle (Vertical Trackpad, Horizontal Trackpad, Horizontal QWERTY Keyboard with arrows, latched Shift, and Copy/Paste/Undo/Redo presets).
- 2-finger multi-touch gestures (scroll, tap right-click, pinch-to-zoom), holdable `LCLK` drag-select, and host-aware 5th side button (PC `ESC` / Android `AC Back`).
- Native Wayland SHM + Cairo TrueType HUD (`libcairo.so.2`, `DejaVu Sans`).
- Dual-slot A/B standalone installer (`scripts/install_standalone.ps1`) and Spotify removal script (`scripts/remove_spotify.sh`).
- GitHub Actions CI (`ci.yml`) and tag-based Release (`release.yml`) pipelines.
