#!/bin/sh
# Install Car Thing HID Salamander plugin & background Python HID daemon on llizardOS (Void Linux armv7l).
# - Safely remounts read-only / rw during install and restores ro on exit.
# - Keeps llizardOS's BlueZ & Mercury BLE GATT daemon running (--keep-bluez) while adding -C (--compat) for Classic HID SDP.
# - Starts paused on boot (--start-paused) so llizardOS menus/apps work untouched until 'Car Thing HID' is opened.

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_DIR="/usr/lib/llizard/plugins"
HID_DIR="/var/lib/carthing-hid"
SV_DIR="/etc/sv/carthing-hid"
RUNSVDIR="/etc/runit/runsvdir/default"

remount_ro() {
    sync
    mount -o remount,ro / 2>/dev/null || true
}

echo "=== Installing Car Thing HID Salamander Plugin for llizardOS ==="

# 1. Check / install python3 on Void Linux (if missing)
if ! command -v python3 >/dev/null 2>&1; then
    echo " -> python3 not found; attempting install via xbps-install..."
    mount -o remount,rw /
    trap remount_ro EXIT
    if ! xbps-install -Sy python3; then
        echo " [!] Failed to install python3 via xbps-install."
        echo "     Share internet over USB RNDIS (or Wi-Fi) and run: mount -o remount,rw / && xbps-install -Sy python3"
        exit 1
    fi
fi

# 2. Check compiled 32-bit armv7l Salamander plugin (.so)
if [ ! -f "$SCRIPT_DIR/hid_thing.so" ]; then
    echo " [!] hid_thing.so not found next to this script."
    echo "     Download hid-thing-llizardos-<version>.zip from GitHub Releases or build with:"
    echo "     make CROSS_COMPILE=arm-linux-gnueabihf-"
    exit 1
fi

# 3. Deploy shared Python Bluetooth HID core to persistent rw /var/lib (/dev/settings)
mkdir -p "$HID_DIR"
rm -rf "$HID_DIR/carthing_hid"
cp "$SCRIPT_DIR/payload/run_hid.py" "$HID_DIR/run_hid.py"
cp -r "$SCRIPT_DIR/payload/carthing_hid" "$HID_DIR/carthing_hid"
if [ ! -f "$HID_DIR/config.json" ] && [ -f "$SCRIPT_DIR/payload/config.json" ]; then
    cp "$SCRIPT_DIR/payload/config.json" "$HID_DIR/config.json"
fi
chmod +x "$HID_DIR/run_hid.py"
echo " -> Deployed Python HID core to $HID_DIR"

# 4. Remount read-only rootfs (/) rw to install plugin, BlueZ -C compat, and runit service
mount -o remount,rw /
trap remount_ro EXIT

mkdir -p "$PLUGIN_DIR"
cp "$SCRIPT_DIR/hid_thing.so" "$PLUGIN_DIR/hid_thing.so"
chmod 0755 "$PLUGIN_DIR/hid_thing.so"
echo " -> Installed Salamander plugin: $PLUGIN_DIR/hid_thing.so"

# 5. Ensure stock llizardOS BlueZ enables -C (--compat /var/run/sdp) & dual-mode Class while keeping Mercury BLE intact
BT_NEEDS_RESTART=0
if [ -f /etc/sv/bluetoothd/run ] && ! grep -q -- "-C" /etc/sv/bluetoothd/run; then
    sed -i 's|bluetoothd|bluetoothd -C -P input|' /etc/sv/bluetoothd/run
    BT_NEEDS_RESTART=1
    echo " -> Enabled BlueZ SDP compatibility (-C -P input) in /etc/sv/bluetoothd/run"
fi

if [ -f /etc/bluetooth/main.conf ] && ! grep -q "0x0025c0" /etc/bluetooth/main.conf; then
    cat << 'EOF' >> /etc/bluetooth/main.conf
Class = 0x0025c0
ControllerMode = dual
DiscoverableTimeout = 0
PairableTimeout = 0
EOF
    BT_NEEDS_RESTART=1
    echo " -> Added Classic HID Class & dual-mode settings to /etc/bluetooth/main.conf"
fi

# 6. Install Void Linux runit service (with /run/runit/supervise.* symlink for ro rootfs!)
if [ -d /etc/sv ] && [ -d "$RUNSVDIR" ]; then
    mkdir -p "$SV_DIR"
    cat << 'EOF' > "$SV_DIR/run"
#!/bin/sh
exec 2>&1
sv check dbus >/dev/null || exit 1
sv check bluetooth_adapter >/dev/null || exit 1
sv check bluetoothd >/dev/null || exit 1
[ -d /sys/class/bluetooth/hci0 ] || exit 1
exec /usr/bin/python3 -u /var/lib/carthing-hid/run_hid.py \
    --standalone --keep-bluez --start-paused --ui sock --sock /tmp/carthing-hid.sock \
    >/tmp/carthing-hid-sock.log 2>&1
EOF
    chmod +x "$SV_DIR/run"
    rm -rf "$SV_DIR/supervise"
    ln -sf /run/runit/supervise.carthing-hid "$SV_DIR/supervise"
    ln -sf "$SV_DIR" "$RUNSVDIR/carthing-hid"
    echo " -> Installed runit service: $RUNSVDIR/carthing-hid"
fi

# 7. Remount / read-only and restart services
trap - EXIT
remount_ro

if [ "$BT_NEEDS_RESTART" = "1" ] && command -v sv >/dev/null 2>&1; then
    sv restart bluetoothd 2>/dev/null || true
    sleep 2
    sv restart mercury 2>/dev/null || true
fi

if command -v sv >/dev/null 2>&1; then
    sv restart carthing-hid 2>/dev/null || true
    sv restart llizardGUI 2>/dev/null || true
fi

echo "=== Done! Open 'Utilities -> Car Thing HID' in the llizardOS launcher. ==="
echo "    (Quick-click Back to switch HID modes; hold Back to return to the launcher.)"
