#!/usr/bin/env bash
# ==============================================================================
# Spotify Car Thing Bluetooth HID Controller - Setup Script
# ==============================================================================
set -e

if [ "$EUID" -ne 0 ]; then
  echo "[-] Please run as root: sudo bash scripts/setup.sh"
  exit 1
fi

echo "[*] Step 1: Updating APT repositories..."
apt-get update

echo "[*] Step 2: Installing core system dependencies..."
apt-get install -y \
    bluez \
    bluez-tools \
    python3 \
    python3-pip \
    python3-evdev \
    python3-dbus \
    python3-pygame \
    python3-gi \
    libbluetooth-dev

echo "[*] Step 3: Installing Python packages..."
pip3 install --upgrade pip
pip3 install -r requirements.txt || true

echo "[*] Step 4: Configuring BlueZ for HID peripheral mode (-P input --compat)..."
mkdir -p /etc/systemd/system/bluetooth.service.d/

cat << 'EOF' > /etc/systemd/system/bluetooth.service.d/override.conf
[Service]
ExecStart=
ExecStart=/usr/lib/bluetooth/bluetoothd -P input --compat
EOF

echo "[*] Step 5: Reloading systemd and restarting bluetooth service..."
systemctl daemon-reload
systemctl restart bluetooth

echo "[*] Step 6: Setting Bluetooth adapter discoverability..."
bluetoothctl power on || true
bluetoothctl discoverable-timeout 0 || true
bluetoothctl pairable-timeout 0 || true

echo "[+] Setup successfully completed!"
echo "[*] You can now test inputs with: python3 scripts/identify_inputs.py"
echo "[*] Start the HID daemon with: sudo python3 src/firmware/main.py"
