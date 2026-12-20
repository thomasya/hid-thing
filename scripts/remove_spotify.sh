#!/bin/sh
# Remove stock Spotify services & UI from a freshly flashed Thing Labs Car Thing
# Keeps: ADB (usbgadget), Weston (Wayland), backlight, earlyoom, and supervisor.d drop-ins.
# Safely remounts rootfs read-write, applies changes, syncs, and remounts read-only.

set -e

echo "=== Removing Spotify services & UI from Car Thing ==="

# 1. Stop running Spotify processes
supervisorctl stop superbird chromium swupdate bluetoothd 2>/dev/null || true
killall -9 qt-superbird-app superbird chrome swupdate 2>/dev/null || true

# 2. Remount rootfs read-write
mount -o remount,rw /

# 3. Backup original supervisord.conf once
if [ ! -f /etc/supervisord.conf.orig ]; then
    cp -a /etc/supervisord.conf /etc/supervisord.conf.orig
fi

# 4. Write clean supervisord.conf (only backlight + earlyoom + /etc/supervisor.d/*.conf)
cat << 'EOF' > /etc/supervisord.conf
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

# 5. Remove Spotify splash background from Weston config so it boots straight to dark screen
if [ -f /etc/aml-weston.ini ]; then
    if [ ! -f /etc/aml-weston.ini.orig ]; then
        cp -a /etc/aml-weston.ini /etc/aml-weston.ini.orig
    fi
    sed -i 's|^background-image=.*|#background-image=removed|' /etc/aml-weston.ini
    sed -i 's|^background-color=.*|background-color=0xff0d1117|' /etc/aml-weston.ini
fi

# 6. Delete stock Spotify app, webapp, voice models, and Chromium kiosk
rm -rf /usr/share/qt-superbird-app /usr/bin/qt-superbird-app /usr/bin/chromium-browser /var/cache/chrome_storage /etc/qt-superbird-app

# 7. Flush writes and remount rootfs read-only for power-loss safety
sync
mount -o remount,ro /

echo "=== Spotify removed cleanly! Rootfs remounted read-only. ==="
