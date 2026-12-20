# Architecture

Technical overview of the **Car Thing HID** on-device Bluetooth Classic HID controller.

---

## 1. Runtime Stack (On-Device)

- **Hardware / OS:** Amlogic S905D2, Linux 4.9.113 (`aarch64` kernel, **32-bit ARM userland**), Thing Labs modded Superbird OS, BlueZ 5.49, Weston Wayland (`480×800` panel with `transform=90`), `libcairo.so.2` + `DejaVu Sans`.
- **Standalone Mode (`--ui wayland`):** `/var/lib/carthing-hid/run_hid.py --standalone` managed by `supervisord` (`/etc/supervisor.d/carthing-hid.conf` on both A/B slots `/dev/system_a` & `/dev/system_b`).
- **DeskThing Mode (`--ui ws-ipc --ignore-back-btn`):** Same Python core launched by [ecosystems/deskthing/server/index.js](../ecosystems/deskthing/server/index.js) serving `ws://127.0.0.1:8766` to DeskThing's Chrome 69 HTML5 client (`ecosystems/deskthing/client/`).
- **Persistence:** Code and `config.json` live in `/var/lib/carthing-hid/` (shared RW `/dev/settings` partition). Rootfs `/` stays read-only.

---

## 2. Package Layout (`src/carthing_hid/`)

| Module | Responsibility |
| :--- | :--- |
| `__init__.py` | `APP_VERSION` (stamped by `.github/workflows/release.yml`). |
| `config.py` | Loads `config.json` (merged onto defaults), enabled modes, and key/consumer action parser. |
| `constants.py` | Evdev device nodes, Bluetooth L2CAP/HID constants, keycodes, and mode IDs. |
| `bluetooth.py` | Stock BlueZ 5.49 (`ControllerMode = dual`, `btmgmt sc on`, `btmgmt advertising off`), `libbluetooth.so` SDP HID registration, `bluetoothctl --agent NoInputNoOutput` pairing agent, L2CAP PSM 17/19 server & reconnect, device switcher, and HID report senders. |
| `touch.py` | 200Hz single-finger cursor/tap engine and 2-finger gesture state machine (scroll, pinch, right-click). |
| `keyboard.py` | 800×480 QWERTY/`123`/arrow layout, hit-testing, sticky modifiers, and double-tap Shift latch. |
| `controller.py` | `CarThingHID` coordinator: non-blocking `select()` loop, buttons, dial, mode cycle, pause/resume, and IPC command handler. |
| `ui/base.py` | `UIAdapter` interface and `HeadlessUI`. |
| `ui/cairo_canvas.py` | Color palette and `ctypes` bindings for `/usr/lib/libcairo.so.2`. |
| `ui/wayland.py` | Raw Wayland SHM client (`/run/wayland/wayland-0`) and 30fps dirty-frame render loop. |
| `ui/views.py` | Unified 800×480 Trackpad, Keyboard, and BT Device Picker HUD renderers. |
| `ui/ipc_bridge.py` | Stdlib RFC 6455 localhost WebSocket (`ws-ipc`) and Unix socket (`sock`) IPC bridge. |

---

## 3. Input Hardware & Coordinate Transforms

| Device Node | Driver | Notes |
| :--- | :--- | :--- |
| `/dev/input/event3` | `tlsc6x_dbg` | 2-finger multi-touch (`ABS_MT_SLOT` 0–1, `X: 0..479`, `Y: 0..799`). |
| `/dev/input/event1` | `rotary@0` | Rotary encoder (`EV_REL`, `REL_HWHEEL` code 6). |
| `/dev/input/event0` | `gpio-keys` | Back (`1`), Presets 1–4 (`2..5`), Dial Press (`28`), 5th Side Button (`50`). |

- **32-bit `struct input_event`:** Unpacked with native `=llHHi` (16 bytes on 32-bit ARM).
- **Trackpad Motion:**
  - **Vertical (Dial at Top):** `dx = -dx_raw * sens_x`, `dy = -dy_raw * sens_y`
  - **Horizontal (Landscape):** `dx = +dy_raw * sens_x`, `dy = -dx_raw * sens_y`
- **Landscape UI Hit-Testing (Keyboard, BT Picker & Chrome):** `px = raw_y`, `py = 479 - raw_x` (`BT Devices` at `x=610..714, y=448..472`; `BACK`/`MODE` at `x=728..768, y=286..432`).

---

## 4. Bluetooth Classic HID Protocol

- **L2CAP Channels:** `PSM 17` (HID Control) and `PSM 19` (HID Interrupt), `SOCK_SEQPACKET` with `BT_SECURITY_MEDIUM`.
- **Combo HID Report Descriptor:**
  - `0x01` **Keyboard:** `[0xA1, 0x01, modifiers, 0x00, key1..key6]` (10 bytes)
  - `0x02` **Mouse:** `[0xA1, 0x02, buttons, dx, dy, wheel]` (6 bytes)
  - `0x03` **Consumer Control:** `[0xA1, 0x03, usage_lo, usage_hi]` (4 bytes — Volume, Media, `AC Back` `0x0224`, `AC Home` `0x0223`)
- **Stock BlueZ 5.49:** Uses `ControllerMode = dual` (avoids BlueZ 5.49's `bredr`-only crash) + `btmgmt advertising off` + `btmgmt sc on` (for Windows `Type=7` Secure Connections reconnect).
