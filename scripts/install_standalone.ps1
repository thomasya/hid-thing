# Standalone Installer for Spotify Car Thing Bluetooth HID Controller
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\install_standalone.ps1
# Removes stock Spotify services and installs Car Thing HID to auto-start on boot (no PC/ADB required).

param(
    [switch]$SkipReboot
)

$ErrorActionPreference = "Stop"

Write-Host "=== Spotify Car Thing Standalone HID Installer ===" -ForegroundColor Cyan

# 1. Verify ADB connection
$devs = (adb devices) -join "`n"
if ($devs -notmatch "\tdevice\b") {
    Write-Error "No Car Thing detected over ADB. Plug it in via USB-C and wait ~15s for it to boot."
    exit 1
}

# 2. Push persistent HID files to /var/lib/carthing-hid (writable /dev/settings partition)
Write-Host "[1/4] Pushing HID controller package and Cairo UI to /var/lib/carthing-hid..." -ForegroundColor Yellow
adb shell "rm -rf /var/lib/carthing-hid/carthing_hid /var/lib/carthing-hid/hid_ui.py && mkdir -p /var/lib/carthing-hid"
adb push .\scripts\run_hid.py /var/lib/carthing-hid/run_hid.py
adb push .\scripts\carthing_hid /var/lib/carthing-hid/carthing_hid
adb push .\config.json /var/lib/carthing-hid/config.json
adb shell "chmod +x /var/lib/carthing-hid/run_hid.py"

# 3. Push and run Spotify removal script
Write-Host "[2/4] Removing stock Spotify services & UI..." -ForegroundColor Yellow
adb push .\scripts\remove_spotify.sh /tmp/remove_spotify.sh
adb shell "sed -i 's/\r$//' /tmp/remove_spotify.sh && chmod +x /tmp/remove_spotify.sh && /tmp/remove_spotify.sh"

# 4. Install supervisord autostart drop-in
Write-Host "[3/4] Installing supervisord autostart service (/etc/supervisor.d/carthing-hid.conf)..." -ForegroundColor Yellow
$supConf = @'
[program:carthing-hid]
command=/usr/bin/python3 /var/lib/carthing-hid/run_hid.py --standalone
directory=/var/lib/carthing-hid
environment=CARTHING_STANDALONE="1",XDG_RUNTIME_DIR="/run/wayland/"
autostart=true
autorestart=true
startsecs=2
priority=95
redirect_stderr=true
stdout_logfile=/var/log/carthing-hid.log
stdout_logfile_maxbytes=500KB
stdout_logfile_backups=1
'@

$tmpConf = [System.IO.Path]::GetTempFileName()
[System.IO.File]::WriteAllText($tmpConf, ($supConf -replace "`r`n", "`n"))
adb push $tmpConf /tmp/carthing-hid.conf
Remove-Item $tmpConf -Force

$installConfScript = @'
#!/bin/sh
set -e
mount -o remount,rw /
mkdir -p /etc/supervisor.d
cp /tmp/carthing-hid.conf /etc/supervisor.d/carthing-hid.conf
sync
mount -o remount,ro /

OTHER=""
if grep -q "mmcblk0p14" /proc/cmdline; then
    OTHER="/dev/mmcblk0p15"
elif grep -q "mmcblk0p15" /proc/cmdline; then
    OTHER="/dev/mmcblk0p14"
fi
if [ -n "$OTHER" ] && [ -b "$OTHER" ]; then
    mkdir -p /tmp/other_root
    if mount -t ext4 "$OTHER" /tmp/other_root 2>/dev/null; then
        mkdir -p /tmp/other_root/etc/supervisor.d
        cp /tmp/carthing-hid.conf /tmp/other_root/etc/supervisor.d/carthing-hid.conf
        sync
        umount /tmp/other_root
    fi
    rmdir /tmp/other_root 2>/dev/null || true
fi
rm -f /tmp/carthing-hid.conf /tmp/remove_spotify.sh /tmp/install_sup.sh
'@
$tmpScript = [System.IO.Path]::GetTempFileName()
[System.IO.File]::WriteAllText($tmpScript, ($installConfScript -replace "`r`n", "`n"))
adb push $tmpScript /tmp/install_sup.sh
Remove-Item $tmpScript -Force
adb shell "chmod +x /tmp/install_sup.sh && /tmp/install_sup.sh"

Write-Host "[4/4] Standalone installation complete!" -ForegroundColor Green

if (-not $SkipReboot) {
    Write-Host "Rebooting Car Thing to verify standalone boot..." -ForegroundColor Cyan
    adb shell "sync && reboot"
    Write-Host "Car Thing is rebooting. It will launch directly into the HID Trackpad/Keyboard HUD (~15s) and works on any 5V USB power source without ADB." -ForegroundColor Green
}
