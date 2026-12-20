# Car Thing HID — DeskThing App

DeskThing app wrapper for **Car Thing HID**. All Bluetooth Classic HID (`PSM 17`/`19`), 2-finger gestures, and keyboard logic run **natively on the Car Thing** via the shared Python `carthing_hid` core — zero PC-side HID drivers or synthetic OS input injection.

## How It Works
- `server/index.js`: Minimal Node.js ADB bootstrapper (~120 lines, zero npm dependencies). On app start, it deploys `payload/` to `/var/lib/carthing-hid/` and starts `python3 /var/lib/carthing-hid/run_hid.py --standalone --ui ws-ipc --port 8766` on the Car Thing (+ `adb forward tcp:8766 tcp:8766` for desktop web preview).
- `client/`: Lightweight HTML5/CSS/JS HUD rendering Trackpad (Vertical & Horizontal), QWERTY Keyboard, and Bluetooth Device Picker views, connected directly to `ws://127.0.0.1:8766` on the Car Thing. Automatically sends `pause` when switching away to another DeskThing app and `resume` when returning.

> **Power & PC Requirement:** DeskThing's Chromium client is a thin client that requires **DeskThing Desktop** on a PC over USB (`adb reverse`) to serve apps and app switching — it cannot run standalone on DC power alone. Once running, Bluetooth HID still talks directly from the Car Thing to any PC or phone. For DC-power-only / 100% untethered wireless use, use **Standalone mode** instead.

## Build `.zip` Package
```powershell
python .\ecosystems\deskthing\build_zip.py
```
Outputs `dist/hid-thing-deskthing-<version>.zip`, ready to load in **DeskThingServer → Apps → Import App**.

## Live Local Testing (Without Flashing DeskThing)
1. On your connected Car Thing, start the `ws-ipc` daemon and forward port `8766`:
   ```powershell
   adb forward tcp:8766 tcp:8766
   adb shell "supervisorctl stop carthing-hid ; python3 /var/lib/carthing-hid/run_hid.py --standalone --ui ws-ipc --port 8766"
   ```
2. Serve `ecosystems/deskthing/client` and open `http://localhost:8767` in Chrome (`800×480`):
   ```powershell
   python -m http.server 8767 --directory .\ecosystems\deskthing\client
   ```

## Controls in DeskThing
- **Physical Back button:** Owned by DeskThing (opens/closes DeskThing's Apps List cleanly without conflicting with HID mode switching).
- **On-screen `MODE` pill (right strip):** Tap to cycle Vertical Trackpad → Horizontal Trackpad → Keyboard (or close `BT Devices`).
- **On-screen `BT Devices` pill (bottom-right):** Positioned on the right side of the bottom bar, aligned with Standalone and clear of DeskThing's bottom-left overlay button.
