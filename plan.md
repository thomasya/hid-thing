# Roadmap & Future Plans

Pending feature and ecosystem plans for **Car Thing HID** (completed Standalone refactor and DeskThing v0.11 app are already shipped on `main`).

---

## 1. Upcoming Features
- [ ] **Android UX:** Add Android-friendly shortcuts (`AC Home`) and left/right swipe navigation gestures.
- [ ] **Pluggable Keyboard Layouts:** Support additional keyboard languages and customizable layout JSON files.

---

## 2. Parked Ecosystem: llizardOS Salamander Plugin
*Status: Parked on a separate branch due to small user base; kept here for future reference.*

- **Why llizardOS:** Only Car Thing OS with both a native multi-app launcher (`llizardGUI`, Raylib/DRM) and 100% untethered DC-power-only operation (no PC required).
- **Architecture:**
  - Shared on-device Python core (`src/carthing_hid/`) running as a Void Linux `runit` service with `--standalone --keep-bluez --start-paused --ui sock --sock /tmp/carthing-hid.sock` (coexists with `Mercury` BLE via `bluetoothd -C -P input` and `ControllerMode = dual`).
  - Native 32-bit `armv7l` (`arm-linux-gnueabihf-gcc`) C/Raylib Salamander plugin (`hid_thing.so`) exporting `LlzGetPlugin` (`LLZ_CATEGORY_UTILITIES`, `handles_back_button = true`): quick-click Back cycles HID modes, hold Back pauses HID and returns to the launcher.
- **Remaining work if resumed:**
  - [ ] Verify live BlueZ `-C` coexistence with `Mercury` BLE and `hid_thing.so` rendering on real llizardOS hardware (`172.16.42.2`).
  - [ ] Merge the llizardOS branch and enable `gcc-arm-linux-gnueabihf` cross-compile in `.github/workflows/{ci,release}.yml`.
