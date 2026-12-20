# Architecture

Concise technical overview of the standalone Spotify Car Thing Bluetooth HID controller.

---

## 1. Runtime Stack (On-Device)

- **Hardware / OS:** Amlogic S905D2, Linux 4.9.113 (`aarch64` kernel, **32-bit ARM userland**), Thing Labs modded Superbird OS, BlueZ 5.49, Weston Wayland (`480x800` panel with `transform=90`), `libcairo.so.2` + `DejaVu Sans`.
- **Entrypoint:** `/var/lib/carthing-hid/run_hid.py --standalone` managed by `supervisord` (`/etc/supervisor.d/carthing-hid.conf` installed on both A/B rootfs slots `mmcblk0p14` & `mmcblk0p15`).
- **Persistence:** Code and `config.json` live on `/var/lib/carthing-hid/` (writable `/dev/settings` partition shared across A/B slots). Rootfs `/` remains read-only.

---

## 2. Package Layout (`src/carthing_hid/`)

| Module | Responsibility |
| :--- | :--- |
| `__init__.py` | `APP_VERSION` (stamped by `.github/workflows/release.yml` on tag release). |
| `config.py` | Loads `config.json` (deep-merged onto defaults), resolves enabled modes, parses button actions & key chords. |
| `constants.py` | Evdev device nodes, Bluetooth L2CAP/HID constants, keycodes, and mode IDs. |
| `bluetooth.py` | Stock BlueZ 5.49 startup (`ControllerMode = dual`, `btmgmt sc on`, `btmgmt advertising off`), `libbluetooth.so` SDP HID registration, `bluetoothctl` PTY `NoInputNoOutput` pairing agent, L2CAP PSM 17/19 server & round-robin reconnect, device list/switch/forget APIs, and HID report senders. |
| `touch.py` | 200Hz single-finger cursor/tap engine and 2-finger gesture-lock state machine (scroll, pinch-to-zoom, 2-finger tap right-click). |
| `keyboard.py` | 800×480 QWERTY/`123`/arrow layout, hit-testing, sticky modifiers, and double-tap Shift latch. |
| `controller.py` | `CarThingHID` coordinator: non-blocking `select()` loop over `evdev`, hardware buttons, rotary dial, mode cycling, pause/resume lifecycle, and IPC actions. |
| `ui/base.py` | `UIAdapter` interface and `HeadlessUI` adapter. |
| `ui/cairo_canvas.py` | Color palette and `ctypes` bindings for `/usr/lib/libcairo.so.2`. |
| `ui/wayland.py` | Raw Wayland SHM client (`/run/wayland/wayland-0`) and 30fps dirty-frame render loop. |
| `ui/views.py` | Trackpad (Vertical/Horizontal), Keyboard, and Bluetooth Device Picker HUD renderers. |
| `ui/ipc_bridge.py` | Stdlib localhost WebSocket and Unix domain socket UI/control IPC bridge. |

---

## 3. Input Hardware & Coordinate Transforms

| Device Node | Driver | Notes |
| :--- | :--- | :--- |
| `/dev/input/event3` | `tlsc6x_dbg` | Capacitive 2-finger multi-touch (`ABS_MT_SLOT` 0–1, `X: 0..479`, `Y: 0..799`). |
| `/dev/input/event1` | `rotary@0` | Rotary encoder (`EV_REL`, `REL_HWHEEL` code 6). |
| `/dev/input/event0` | `gpio-keys` | Back (`1`), Presets 1–4 (`2..5`), Dial Press (`28`), 5th Side Button (`50`). |

- **32-bit `struct input_event`:** Parsed with native `=llHHi` (16 bytes on 32-bit ARM userland).
- **Trackpad Motion:**
  - **Vertical (Dial at Top):** `dx = -dx_raw * sens_x`, `dy = -dy_raw * sens_y`
  - **Horizontal (Landscape):** `dx = +dy_raw * sens_x`, `dy = -dx_raw * sens_y`
- **Landscape UI Hit-Testing (Keyboard & BT Picker):** `px = raw_y`, `py = 479 - raw_x`.

---

## 4. Bluetooth Classic HID Protocol

- **L2CAP Channels:** `PSM 17` (HID Control — responds to `GET_REPORT`, `GET_PROTOCOL`, and control handshakes) and `PSM 19` (HID Interrupt — sends input reports), both using `SOCK_SEQPACKET` with `BT_SECURITY_MEDIUM`.
- **Combo HID Report Descriptor (3 Report IDs):**
  - `0x01` **Keyboard:** `[0xA1, 0x01, modifiers, 0x00, key1..key6]` (10 bytes)
  - `0x02` **Mouse:** `[0xA1, 0x02, buttons, dx, dy, wheel]` (6 bytes)
  - `0x03` **Consumer Control:** `[0xA1, 0x03, usage_lo, usage_hi]` (4 bytes — Volume, Media, Android `AC Back` `0x0224`, `AC Home` `0x0223`)
- **Stock BlueZ 5.49 Compatibility:** Running `ControllerMode = dual` avoids BlueZ 5.49's `bredr`-only NULL-pointer crash in `settings_changed()`, while `btmgmt advertising off` suppresses BLE advertising and `btmgmt sc on` ensures Windows Secure Connections (`Type=7`) link keys reconnect reliably.
