# Implementation Checklist: AI Automated Code vs. Manual Hardware Actions

This guide lists the complete sequence of steps required to deploy the Bluetooth HID firmware onto your Spotify Car Thing. It is organized into:
1. **[AI Automated] Tasks**: Complete code, configuration files, descriptors, and scripts already created and verified in this repository.
2. **[User Manual] Actions**: Physical hardware actions (buttons, cables, flashing, pairing) that require your hands on the Car Thing and host computer.

---

## Master Responsibility Matrix

| Step | Phase | Task Description | Type | Tools / File Reference |
| :---: | :--- | :--- | :---: | :--- |
| **1** | Repository Setup | Architecture, Packet Specifications & Docs | **[AI Automated]** | `README.md`, `docs/ARCHITECTURE.md` |
| **2** | Hardware Prep | Boot Car Thing into USB Burn Mode | **[User Manual]** | Hardware Preset Buttons 1 & 4 + USB-C |
| **3** | Base Linux OS | Flash Debian Rootfs onto Car Thing | **[User Manual]** | `superbird-debian-kiosk` via **terbium.app** |
| **4** | Direct Shell Access | Connect via ADB Shell (Zero Network Setup) | **[User Manual]** | `adb shell` |
| **5** | Deploy Codebase | Push Repository & Run Setup Script | **[User Manual]** | `adb push` + `sudo bash scripts/setup.sh` |
| **6** | Install Packages | Run Setup Script on Car Thing | **[User Manual]** | `bash scripts/setup.sh` |
| **7** | BlueZ Override | Systemd Drop-in to Disable Host Input Plugin | **[AI Automated]** | `systemd/bluetooth.override.conf` |
| **8** | Hardware Discovery | Linux Input Nodes Detection Tool | **[AI Automated]** | `scripts/identify_inputs.py` |
| **9** | Confirm Inputs | Run Identification Tool & Verify Hardware | **[User Manual]** | `python3 scripts/identify_inputs.py` |
| **10** | Bluetooth Server | Dual L2CAP Sockets & D-Bus SDP Profile | **[AI Automated]** | `src/firmware/hid/bt_server.py`, `sdp_record.xml` |
| **11** | HID Descriptors | Mouse & Keyboard Report Serializer | **[AI Automated]** | `src/firmware/hid/descriptor.py` |
| **12** | Touchpad Engine | 90° Coordinate Rotation & Delta Smoothing | **[AI Automated]** | `src/firmware/input/touchpad_engine.py` |
| **13** | Keyboard Engine | Full Horizontal QWERTY Touch Layout | **[AI Automated]** | `src/firmware/input/keyboard_engine.py` |
| **14** | Framebuffer UI | Pygame 60 FPS Direct `/dev/fb0` Rendering | **[AI Automated]** | `src/firmware/ui/renderer.py` |
| **15** | Orchestrator | Mode Manager & Main Event Loop | **[AI Automated]** | `src/firmware/main.py`, `config.json` |
| **16** | Service Daemon | Auto-Start Systemd Service Unit | **[AI Automated]** | `systemd/carthing-hid.service` |
| **17** | Pairing & Usage | Pair with Host PC and Test Mouse & Typing | **[User Manual]** | Windows/Mac Bluetooth UI & Testing |

---

## Detailed Step-by-Step Instructions

### Step 2: Boot Car Thing into USB Burn Mode [User Manual]
1. Unplug the USB-C cable from the Car Thing.
2. Locate the 4 preset buttons along the top edge of the device.
3. Hold down **Button 1** (far left) and **Button 4** (far right) simultaneously.
4. While holding both buttons, plug the USB-C cable into your host computer.
5. Keep holding for **2 to 3 seconds**, then release. The screen will stay dark; this is expected (Amlogic USB Burning Mode).

### Step 3: Flash Debian Rootfs [User Manual]
1. Open **[terbium.app](https://terbium.app)** in Chrome or Edge.
2. Click **Connect Device** and select `GX-CHIP`.
3. Compress or select the **`superbird-debian-kiosk`** release dump folder.
4. Click **Restore Local Folder** (or upload the `.zip`), and allow the browser to flash.
5. Once completed, click **Reboot Device**.

---

### Step 4: Direct Terminal Access via ADB [User Manual]
Because the `superbird-debian-kiosk` image comes with ADB enabled out of the box, you do **not** need to configure static IPs, subnet masks, or virtual Ethernet adapters.

1. Open **PowerShell** on your Windows PC.
2. Verify the device is connected:
   ```powershell
   adb devices
   ```
   *(It will report `12345678 device`).*
3. Open an interactive root shell:
   ```powershell
   adb shell
   ```
   You are now logged directly into the Car Thing's Linux shell as root!

---

### Step 5 & 6: Deploy Codebase & Run Setup Script [User Manual + AI Code]
From PowerShell on your PC, you can copy the entire codebase onto the device instantly via ADB:

```powershell
# 1. Create target directory on the Car Thing
adb shell "mkdir -p /opt/carthing-bluetooth-hid"

# 2. Push repository files to the Car Thing
adb push . /opt/carthing-bluetooth-hid/

# 3. Enter the shell and execute setup
adb shell "cd /opt/carthing-bluetooth-hid && sudo bash scripts/setup.sh"
```
The script will automatically:
- Install `bluez`, `bluez-tools`, `python3-evdev`, `python3-dbus`, and `python3-pygame`.
- Install the BlueZ override configuration (`/etc/systemd/system/bluetooth.service.d/override.conf`).
- Restart the Bluetooth daemon with `-P input --compat`.
The script will automatically:
- Install `bluez`, `bluez-tools`, `python3-evdev`, `python3-dbus`, `python3-pygame`.
- Install the BlueZ override configuration (`/etc/systemd/system/bluetooth.service.d/override.conf`).
- Restart the Bluetooth daemon with `-P input --compat`.

---

### Step 8 & 9: Verify Input Devices [User Manual + AI Code]
Run the automated hardware detection script:
```bash
python3 scripts/identify_inputs.py
```
1. **Touch the screen**: Confirm event readings appear (e.g. `ABS_MT_POSITION_X` on `/dev/input/event0`).
2. **Turn the dial**: Confirm relative wheel events appear (e.g. `REL_WHEEL` on `/dev/input/event1`).
3. **Press the 5 buttons**: Confirm button key codes appear (e.g. `KEY_1`, `KEY_2`, `KEY_ENTER`).
If your kernel uses different event node numbers (e.g. `event1` for touch instead of `event0`), update `config.json` accordingly.

---

### Step 16: Enable Autostart Service [User Manual]
```bash
sudo cp systemd/carthing-hid.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now carthing-hid.service
```

---

### Step 17: Bluetooth Pairing [User Manual]
1. Open the Bluetooth pairing terminal:
   ```bash
   bluetoothctl
   power on
   discoverable on
   pairable on
   agent NoInputNoOutput
   default-agent
   ```
2. On your PC/Mac:
   - Go to **Bluetooth Settings** $\rightarrow$ **Add Device**.
   - Select **CarThing-HID**.
   - Pairing will complete immediately without requiring a PIN.
3. Test the controls:
   - **Vertical Mode**: Touch and drag to move mouse; turn dial to scroll; click bottom buttons to left/right click.
   - **Switch to Horizontal Mode**: Tap the mode switch button; use the on-screen QWERTY keyboard to type into any text field on your PC!
