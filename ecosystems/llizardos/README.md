# Car Thing HID — llizardOS Salamander Plugin

Native C / Raylib **Salamander plugin** (`hid_thing.so`, 32-bit `armv7l`) for **[llizardOS](https://github.com/pautown/llizardOS)** (`pautown/llizard`).

Unlike DeskThing, **llizardOS runs 100% on-device on DC wall power with no PC required**, while still giving you an on-screen multi-app launcher (`Utilities → Car Thing HID`).

## Architecture
- **On-Device Python HID Daemon (`payload/`):** Runs the shared `src/carthing_hid` Bluetooth Classic HID core as a `runit` service:
  ```sh
  python3 /var/lib/carthing-hid/run_hid.py --standalone --keep-bluez --start-paused --ui sock --sock /tmp/carthing-hid.sock
  ```
  - `--keep-bluez`: Attaches Classic HID SDP + L2CAP (`PSM 17`/`19`) alongside llizardOS's existing BlueZ & `Mercury` BLE GATT daemon (`ControllerMode = dual`, `bluetoothd -C -P input`).
  - `--start-paused`: Boots with input capture paused so llizardOS menus and other Salamander apps work normally until you open **Car Thing HID** (which sends `resume` on open and `pause` on exit).
  - Full 200Hz `/dev/input/event*` polling while active gives **2-finger scroll, 2-finger tap right-click, 2-finger pinch-to-zoom, and holdable `LCLK` drag-select** (with automatic `LlzInputState` socket fallback when `--no-evdev` is used).
- **Native C/Raylib Salamander Plugin (`hid_thing.so`):**
  - Exports `const LlzPluginAPI *LlzGetPlugin(void)` matching `pautown/llizard`'s exact ABI (`LLZ_CATEGORY_UTILITIES`, `handles_back_button = true`).
  - **Conflict-free Back button:** Quick-click **Back** cycles Vertical Trackpad → Horizontal Trackpad → Keyboard (or closes `BT Devices`); **hold Back** pauses HID capture and exits cleanly back to the llizardOS launcher (keeping Bluetooth paired in the background).

## Cross-Compile for llizardOS (`armv7l` 32-bit ARM hard-float)
> **Note:** Although the Car Thing's CPU/kernel is 64-bit, `llizardOS` uses a 32-bit Void Linux `armv7l` rootfs (`llizardGUI` is a 32-bit `armv7l` ELF), so Salamander `.so` plugins **must** be compiled with `arm-linux-gnueabihf-gcc`.

On Linux (Ubuntu/Debian with `gcc-arm-linux-gnueabihf`):
```bash
cd ecosystems/llizardos
make CROSS_COMPILE=arm-linux-gnueabihf-
```
Outputs `hid_thing.so` (zero external build dependencies — Raylib symbols resolve dynamically from `llizardGUI`).

To run the native C IPC parser unit test on Linux:
```bash
make test
```

## Build Release Bundle
```bash
python ecosystems/llizardos/build_bundle.py
```
Outputs `dist/hid-thing-llizardos-<version>.zip` (including `hid_thing.so` when built).

## Install on llizardOS (`172.16.42.2` over USB RNDIS SSH)
1. Ensure `python3` is installed on llizardOS (`install_llizardos.sh` runs `xbps-install -Sy python3` automatically if internet is shared over USB/Wi-Fi).
2. Copy and extract `hid-thing-llizardos-<version>.zip` onto your llizardOS Car Thing:
   ```bash
   scp hid-thing-llizardos-v0.0.6.zip root@172.16.42.2:/tmp/
   ssh root@172.16.42.2 "cd /tmp && unzip -o hid-thing-llizardos-v0.0.6.zip -d hid-llz && chmod +x hid-llz/install_llizardos.sh && /tmp/hid-llz/install_llizardos.sh"
   ```
3. Open **Utilities → Car Thing HID** in the llizardOS launcher and pair **`Car Thing HID`** from your PC or phone's Bluetooth settings.
