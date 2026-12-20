# Multi-Ecosystem Implementation Plan

Implementation plan for packaging **Car Thing HID** for **DeskThing** and **llizardOS** while keeping the **Standalone firmware** intact and reusing the on-device Python Bluetooth HID core across all targets.

---

## 1. Targets

1. **Standalone (Existing — Primary):** Thing Labs modded stock OS (`supervisord` + Wayland SHM/Cairo HUD + GitHub Pages WebUSB installer).
2. **DeskThing App (`ecosystems/deskthing/`):** Installable `.zip` app (`manifest.json` + Chromium `client/` HUD on Car Thing + minimal ADB bootstrapper `server/index.js`). All HID & Bluetooth logic runs on the Car Thing.
3. **llizardOS Plugin (`ecosystems/llizardos/`):** Native `raylib` **Salamander** shared-library plugin (`hid_thing.so`) launched from the llizardOS app menu. All HID & Bluetooth logic runs on the Car Thing.

---

## 2. Architecture

All three targets run the **same Python `carthing_hid` engine on the Car Thing**; only the UI adapter changes (`--ui wayland` vs `--ui ipc`).

```text
┌─────────────────────────────────────────────────────────────────────┐
│                   Spotify Car Thing (On-Device)                     │
│                                                                     │
│   /dev/input/event0..3 ──► [ src/carthing_hid/ (Python Core) ]      │
│   config.json ───────────► • Stock BlueZ Classic HID (PSM 17 & 19)  │
│                            • 200Hz evdev + 2-finger gesture engine  │
│                            • QWERTY / Shift-latch / custom actions  │
│                            • Paired BT device switcher              │
│                            • Pause / Resume lifecycle               │
│                                        │                            │
│                    Pluggable UI Adapter (`--ui ...`)                │
│         ┌──────────────────────────────┼───────────────────────┐    │
│         ▼                              ▼                       ▼    │
│  [--ui wayland]                 [--ui ws-ipc]           [--ui sock] │
│  Wayland SHM + Cairo      Localhost WS (127.0.0.1)     Unix Socket  │
│  (Standalone)              (DeskThing Client UI)       (llizardOS   │
│                                                        Salamander)  │
└────────────────────────────────────────┼────────────────────────────┘
                                         ▼
                      Bluetooth Classic HID (Mouse / Kbd / Media)
                         [ Windows / macOS / Linux / Android ]
```

---

## 3. Repository Layout

```text
hid-thing/
├── config.json
├── src/
│   └── carthing_hid/                # Shared On-Device Python Core
│       ├── __init__.py              # APP_VERSION
│       ├── config.py                # config.json loader & custom key/consumer parser
│       ├── constants.py             # Hardware & HID constants
│       ├── bluetooth.py             # BlueZ Classic HID server & device manager
│       ├── keyboard.py              # Keyboard layout, hitboxes & modifier state
│       ├── touch.py                 # 1-finger & 2-finger gesture engine
│       ├── controller.py            # Coordinator + pause/resume & external input hooks
│       └── ui/
│           ├── base.py              # UIAdapter interface (start, update_state, close)
│           ├── wayland.py           # Native Wayland SHM + Cairo (Standalone)
│           ├── cairo_canvas.py
│           ├── views.py
│           └── ipc_bridge.py        # Stdlib localhost WebSocket + Unix socket bridge
├── scripts/
│   ├── run_hid.py                   # Entrypoint (--standalone | --ui wayland|ws-ipc|sock)
│   ├── install_standalone.ps1
│   └── remove_spotify.sh
├── web/                             # GitHub Pages WebUSB Standalone Installer & Configurator
└── ecosystems/
    ├── deskthing/
    │   ├── public/manifest.json     # DeskThing app manifest
    │   ├── client/                  # HTML5/Canvas HUD -> ws://127.0.0.1:8766 on Car Thing
    │   └── server/index.js          # Minimal ADB bootstrapper (pushes/starts/pauses daemon)
    └── llizardos/
        ├── Makefile                 # Builds hid_thing.so against raylib
        └── salamander_hid.c         # C/raylib HUD -> /tmp/carthing-hid.sock on Car Thing
```

---

## 4. Local IPC Protocol (`ui/ipc_bridge.py`)

Newline-delimited JSON over Unix domain socket (`/tmp/carthing-hid.sock`) or localhost WebSocket (`ws://127.0.0.1:8766`):

- **Daemon → Frontend (`state` broadcast on dirty change):**
  ```json
  {
    "type": "state",
    "version": "v0.0.4",
    "active": true,
    "mode": "vertical_dial_top",
    "enabled_modes": ["vertical_dial_top", "horizontal_touchpad", "horizontal"],
    "connected": true,
    "device_name": "Car Thing HID",
    "host_name": "My-PC",
    "action_text": "",
    "btn_flash": null,
    "btn_held": null,
    "kbd_state": { "shift": false, "shift_locked": false, "symbols": false, "ctrl": false, "alt": false, "gui": false, "pressed": null },
    "bt_devices": [{ "mac": "AA:BB:CC:11:22:33", "name": "My-PC", "is_phone": false, "connected": true }]
  }
  ```
- **Frontend → Daemon (`cmd` messages):**
  - `{"cmd": "resume"}` / `{"cmd": "pause"}` — Enable or pause hardware input capture when switching apps (keeps Bluetooth L2CAP link alive while paused).
  - `{"cmd": "set_mode", "mode": "..."}` / `{"cmd": "toggle_mode"}`
  - `{"cmd": "bt_list"}` / `{"cmd": "bt_connect", "mac": "..."}` / `{"cmd": "bt_disconnect"}` / `{"cmd": "bt_forget", "mac": "..."}`
  - `{"cmd": "input_touch", ...}` / `{"cmd": "input_dial", "delta": 1}` / `{"cmd": "input_button", "id": 1, "down": true}` — Fallback input path when the host launcher (DeskThing / llizardOS) owns `/dev/input`.
  - `{"cmd": "update_config", "config": {...}}` — Live config reload.

---

## 5. Implementation Phases

### Phase 1 — Repo Restructure (`src/carthing_hid/`) & IPC Bridge
- [x] Move `scripts/carthing_hid/` → `src/carthing_hid/` (standard Python `src` layout) and update `run_hid.py`, `install_standalone.ps1`, `.github/workflows/{ci,pages,release}.yml`, and docs.
- [x] Add `ui/base.py` (`UIAdapter`) and `ui/ipc_bridge.py` (stdlib Unix socket + localhost WebSocket server).
- [x] Add `paused` state and external input injection methods (`inject_touch`, `inject_dial`, `inject_button`) to `controller.py`.
- [x] Add CLI flags to `scripts/run_hid.py`: `--ui wayland|ws-ipc|sock|headless`, `--port 8766`, `--sock /tmp/carthing-hid.sock`, `--no-evdev`, and `--keep-bluez` (attaches SDP + L2CAP to an already-running `bluetoothd` if present).
- [x] Add regression test suite (`tests/`) and verify zero regression on Standalone (`--standalone` defaults to `--ui wayland`).

### Phase 2 — DeskThing App (`ecosystems/deskthing/`)
- [x] Create `manifest.json`, `icon.svg`, and `server/index.js` (minimal ADB bootstrapper that deploys `/var/lib/carthing-hid/`, starts `run_hid.py --standalone --ui ws-ipc --port 8766`, and forwards port `8766` for web preview).
- [x] Build `client/` HTML5 HUD (Trackpad, Keyboard, and BT Devices views) matching `views.py`, connected directly to `ws://127.0.0.1:8766` on the Car Thing with automatic `resume`/`pause` on visibility change.
- [x] Map DeskThing app settings (`device_name`, `sensitivity`) to `/var/lib/carthing-hid/config.json`.
- [x] Add `build_zip.py`, automated package tests (`tests/test_deskthing_package.py`), and release step in `.github/workflows/release.yml` to attach `hid-thing-deskthing-<version>.zip` to GitHub Releases.
- [ ] *(Known issues — deferred)* Resolve `BT Devices` UI overlap with DeskThing's button and physical Back button conflict with DeskThing.

### Phase 3 — llizardOS Salamander Plugin (`ecosystems/llizardos/`)
- [x] Wire `--keep-bluez` + `--ui sock --no-evdev` into `install_llizardos.sh` for BlueZ `ControllerMode = dual` coexistence with llizardOS's `Mercury` BLE daemon.
- [x] Implement `salamander_hid.c` (`raylib` renderer for Trackpad, Keyboard, and BT Devices views) & `ipc_client.c` communicating with `run_hid.py --ui sock --no-evdev` over `/tmp/carthing-hid.sock`.
- [x] Send `resume` on plugin open and `pause` on plugin exit (`handles_back_button = true`: quick-click cycles modes, hold exits cleanly back to the llizardOS launcher).
- [x] Add cross-compile `Makefile`, C IPC parser unit test, bundle packager (`build_bundle.py`), `tests/test_llizardos_plugin.py`, and CI/release cross-compile step in `.github/workflows/{ci,release}.yml` to attach `hid-thing-salamander-<version>.so` and `hid-thing-llizardos-<version>.zip`.
