#!/bin/sh
# Switch a Thing Labs Car Thing from Standalone Car Thing HID back to DeskThing-ready Chromium mode.
# Restores /etc/supervisord.conf.orig and removes /etc/supervisor.d/carthing-hid.conf on BOTH A/B slots.

set -e

restore_root() {
    R="$1"
    echo " -> Restoring rootfs at: ${R:-/}"
    if [ -f "$R/etc/supervisord.conf.orig" ]; then
        cp -a "$R/etc/supervisord.conf.orig" "$R/etc/supervisord.conf"
        echo "    • Restored /etc/supervisord.conf from .orig"
    else
        echo "    [!] No /etc/supervisord.conf.orig found on ${R:-/}"
    fi

    if [ -f "$R/etc/aml-weston.ini.orig" ]; then
        cp -a "$R/etc/aml-weston.ini.orig" "$R/etc/aml-weston.ini"
    fi

    if [ -f "$R/etc/supervisor.d/carthing-hid.conf" ]; then
        rm -f "$R/etc/supervisor.d/carthing-hid.conf"
        echo "    • Disabled standalone carthing-hid autostart"
    fi
}

find_inactive_slot() {
    if grep -q "root=/dev/mmcblk0p14" /proc/cmdline; then
        for dev in /dev/system_b /dev/mmcblk0p15; do
            [ -b "$dev" ] && echo "$dev" && return
        done
    elif grep -q "root=/dev/mmcblk0p15" /proc/cmdline; then
        for dev in /dev/system_a /dev/mmcblk0p14; do
            [ -b "$dev" ] && echo "$dev" && return
        done
    fi
}

echo "=== Switching Car Thing from Standalone HID -> DeskThing (Chromium) ==="

supervisorctl stop carthing-hid 2>/dev/null || true
pkill -f '[r]un_hid.py' 2>/dev/null || true

# 1. Restore active slot (/)
mount -o remount,rw /
restore_root ""
sync
mount -o remount,ro /

# 2. Restore inactive A/B slot
OTHER_DEV="$(find_inactive_slot)"
if [ -n "$OTHER_DEV" ]; then
    mkdir -p /tmp/other_root
    if mount -t ext4 "$OTHER_DEV" /tmp/other_root 2>/dev/null; then
        restore_root "/tmp/other_root"
        sync
        umount /tmp/other_root
    fi
    rmdir /tmp/other_root 2>/dev/null || true
fi

if [ ! -x /usr/bin/chromium-browser/chrome ]; then
    echo ""
    echo "[!] WARNING: /usr/bin/chromium-browser/chrome is missing on this device."
    echo "    An older remove_spotify.sh (<= v0.0.5) deleted Chromium from flash."
    echo "    To run DeskThing, re-flash the Thing Labs modded stock ADB image once via https://terbium.app,"
    echo "    then install DeskThing's client and sideload hid-thing-deskthing-<version>.zip."
    exit 2
fi

echo "=== Chromium restored on both A/B slots! Reboot to boot into DeskThing. ==="
