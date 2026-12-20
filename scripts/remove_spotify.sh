#!/bin/sh
# Remove stock Spotify services & UI from BOTH A/B system slots on a Thing Labs Car Thing
# Keeps: ADB (usbgadget), Weston (Wayland), backlight, earlyoom, and supervisor.d drop-ins.
# Safely remounts active rootfs rw, patches active + inactive A/B slot, syncs, and remounts ro.

set -e

patch_root() {
    R="$1"
    echo " -> Patching rootfs at: $R"
    if [ ! -f "$R/etc/supervisord.conf" ]; then
        echo "    [!] Skipping $R (no /etc/supervisord.conf)"
        return
    fi

    if [ ! -f "$R/etc/supervisord.conf.orig" ]; then
        cp -a "$R/etc/supervisord.conf" "$R/etc/supervisord.conf.orig"
    fi

    cat << 'EOF' > "$R/etc/supervisord.conf"
[unix_http_server]
file = /var/run/supervisor.sock

[supervisord]
logfile = /var/log/supervisor/supervisord.log
logfile_maxbytes = 200KB
logfile_backups = 1
pidfile = /var/run/supervisord.pid
childlogdir = /var/log/supervisor

[program:backlight]
command=sp-als-backlight
numprocs=1
autorestart=true
autostart=true
startsecs=0
redirect_stderr=true
stdout_logfile=/var/log/backlight.info
stdout_logfile_maxbytes=1MB
stdout_logfile_backups=3
stdout_events_enabled=false

[program:earlyoom]
command=/usr/bin/earlyoom -f -m 1 -N /etc/notify_oom.sh --avoid "(.*supervisord.*)|(.*bluetooth.*)|(.*python3.*)|(.*weston.*)|(.*btattach.*)|(.*dbus.*)" -g
numprocs=1
autorestart=true
autostart=true
startsecs=0
redirect_stderr=false
stdout_logfile=/var/log/memwatch.info
stdout_logfile_maxbytes=1MB
stdout_logfile_backups=3
stdout_events_enabled=false

[rpcinterface:supervisor]
supervisor.rpcinterface_factory = supervisor.rpcinterface:make_main_rpcinterface

[supervisorctl]
serverurl = unix:///var/run/supervisor.sock

[include]
files = /etc/supervisor.d/*.conf
EOF

    if [ -f "$R/etc/aml-weston.ini" ]; then
        if [ ! -f "$R/etc/aml-weston.ini.orig" ]; then
            cp -a "$R/etc/aml-weston.ini" "$R/etc/aml-weston.ini.orig"
        fi
        sed -i 's|^background-image=.*|#background-image=removed|' "$R/etc/aml-weston.ini"
        sed -i 's|^background-color=.*|background-color=0xff0d1117|' "$R/etc/aml-weston.ini"
    fi

    rm -rf "$R/usr/share/qt-superbird-app" "$R/usr/bin/qt-superbird-app" "$R/usr/bin/chromium-browser" "$R/var/cache/chrome_storage" "$R/etc/qt-superbird-app"
    mkdir -p "$R/etc/supervisor.d"
}

echo "=== Removing Spotify services & UI from BOTH A/B slots ==="

# 1. Stop running Spotify processes
supervisorctl stop superbird chromium swupdate bluetoothd 2>/dev/null || true
killall -9 qt-superbird-app superbird chrome swupdate 2>/dev/null || true

# 2. Patch active slot (/)
mount -o remount,rw /
patch_root ""
sync
mount -o remount,ro /

# 3. Also patch inactive A/B system slot so U-Boot slot flips never restore Spotify
OTHER_DEV=""
if grep -q "root=/dev/mmcblk0p14" /proc/cmdline; then
    OTHER_DEV="/dev/mmcblk0p15"
elif grep -q "root=/dev/mmcblk0p15" /proc/cmdline; then
    OTHER_DEV="/dev/mmcblk0p14"
fi

if [ -n "$OTHER_DEV" ] && [ -b "$OTHER_DEV" ]; then
    mkdir -p /tmp/other_root
    if mount -t ext4 "$OTHER_DEV" /tmp/other_root 2>/dev/null; then
        patch_root "/tmp/other_root"
        sync
        umount /tmp/other_root
    fi
    rmdir /tmp/other_root 2>/dev/null || true
fi

echo "=== Spotify removed cleanly from both A/B slots! ==="
