"""Main CarThingHID coordinator: evdev loop, hardware buttons, rotary dial, and mode cycling."""

import os
import select
import struct
import subprocess
import sys
import time

from .bluetooth import BluetoothHIDServer
from .config import MOUSE_BUTTON_BITS, load_config, parse_consumer_action, parse_key_combo
from .constants import (
    BTN_0,
    CONSUMER_AC_BACK,
    DEV_BUTTONS,
    DEV_DIAL,
    DEV_TOUCH,
    EV_KEY,
    EV_REL,
    HID_KEY_ESC,
    HID_KEY_LEFT,
    HID_KEY_RIGHT,
    KEY_1,
    KEY_2,
    KEY_3,
    KEY_4,
    KEY_BACK,
    KEY_BACKSPACE,
    KEY_ENTER,
    KEY_ESC_BTN,
    KEY_MUTE_BTN,
    MOD_LEFT_CTRL,
    MOD_LEFT_SHIFT,
    MODE_BT_MENU,
    MODE_HORIZONTAL_PAD,
    MODE_KEYBOARD,
    MODE_VERTICAL_PAD,
)
from .keyboard import KeyboardEngine
from .touch import TouchEngine
from .ui import WaylandUI


def parse_evdev_events(data):
    """Unpack native 32-bit/64-bit Linux struct input_event records."""
    events = []
    ev_fmt = "=llHHi"
    ev_size = struct.calcsize(ev_fmt)
    n = len(data) - (len(data) % ev_size)
    for off in range(0, n, ev_size):
        _, _, ev_type, code, val = struct.unpack_from(ev_fmt, data, off)
        events.append((ev_type, code, val))
    return events


class CarThingHID:
    """Coordinates Bluetooth HID, evdev hardware inputs, touch/keyboard engines, and Wayland UI."""

    def __init__(self, adapter="hci0", base_dir=None):
        self.running = True
        self.held_mouse_buttons = 0
        self.fd_map = {}
        self.ui = None

        if base_dir is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        print("=" * 68, flush=True)
        print("    SPOTIFY CAR THING BLUETOOTH HID CONTROLLER", flush=True)
        print("=" * 68, flush=True)

        self.config = load_config(base_dir)
        self.enabled_modes = self.config["enabled_modes"]
        self.mode = self.enabled_modes[0]
        self.prev_mode = self.mode
        self.bt_devices = []
        self.reverse_dial_scroll = bool(self.config.get("touchpad", {}).get("reverse_dial_scroll", False))

        self.bt = BluetoothHIDServer(
            adapter=adapter,
            base_dir=base_dir,
            device_name=self.config.get("device_name", "Car Thing HID"),
            on_state_change=self.ui_update,
            get_mode=lambda: self.mode,
        )
        self.kbd = KeyboardEngine(
            send_key=self.bt.send_keyboard,
            on_toggle_mode=self.toggle_mode,
            on_open_bt_menu=self.open_bt_menu,
            on_sync_ui=self._sync_kbd_ui,
        )
        self.touch = TouchEngine(self)

    def ui_update(self, **kwargs):
        if self.ui:
            if self.mode == MODE_BT_MENU and "connected" in kwargs and "bt_devices" not in kwargs:
                self.bt_devices = self.bt.list_paired_devices()
                kwargs["bt_devices"] = self.bt_devices
            self.ui.update_state(**kwargs)

    def _sync_kbd_ui(self, kbd_state, action=None):
        self.ui_update(action=action, kbd_state=kbd_state)

    def disconnect_host(self):
        self.held_mouse_buttons = 0
        self.bt.disconnect_current_host()

    def open_bt_menu(self):
        if self.mode != MODE_BT_MENU:
            self.prev_mode = self.mode
        self.mode = MODE_BT_MENU
        self.kbd.clear_pressed()
        print("\n[*] Opened Bluetooth Device Selection Page\n", flush=True)
        self.refresh_bt_menu()

    def close_bt_menu(self):
        self.mode = self.prev_mode if self.prev_mode in self.enabled_modes else self.enabled_modes[0]
        print(f"\n[*] Closed Bluetooth Device Page -> {self.mode}\n", flush=True)
        self.ui_update(mode=self.mode, action="")

    def refresh_bt_menu(self, action=None):
        self.bt_devices = self.bt.list_paired_devices()
        self.ui_update(mode=self.mode, bt_devices=self.bt_devices, action=action)

    def handle_bt_menu_tap(self, px, py):
        # Bottom-bar BT Devices toggle / Done / Refresh buttons (y = 440..480)
        if 440 <= py <= 479:
            if 8 <= px <= 120 or 614 <= px <= 718:
                self.close_bt_menu()
                return
            if 510 <= px <= 612:
                self.refresh_bt_menu(action="Device list refreshed")
                return

        # Paired device cards (up to 4 visible, y=56 + idx*94, h=84)
        for idx, dev in enumerate(self.bt_devices[:4]):
            card_y = 56 + idx * 94
            if card_y + 16 <= py <= card_y + 68:
                if 528 <= px <= 662:
                    if dev.get("connected"):
                        self.disconnect_host()
                        self.refresh_bt_menu(action=f"Disconnected {dev.get('name', '')}")
                    else:
                        self.bt.connect_to_host(dev["mac"], on_done=self.refresh_bt_menu)
                    return
                if 666 <= px <= 768:
                    self.bt.forget_host(dev["mac"], on_done=self.refresh_bt_menu)
                    return

    def start_ui(self):
        try:
            for _ in range(20):
                if os.path.exists("/run/wayland/wayland-0"):
                    break
                time.sleep(0.4)
            self.ui = WaylandUI(
                device_name=self.config.get("device_name", "Car Thing HID"),
                enabled_modes=self.enabled_modes,
                button_cfg=self.config.get("buttons", {}),
            )
            if not self.ui.start():
                self.ui = None
            else:
                self.ui.update_state(mode=self.mode, kbd_keys=self.kbd.keys)
        except Exception as e:
            print(f"      [!] UI load notice: {e}", flush=True)
            self.ui = None

    def stop_stock_services(self):
        standalone = os.environ.get("CARTHING_STANDALONE") == "1" or ("--standalone" in sys.argv)
        if standalone:
            print("[1/5] Standalone boot mode — starting HID UI...", flush=True)
            self.start_ui()
            return

        print("[1/5] Stopping stock Spotify app & starting HID UI...", flush=True)
        for cmd in (["supervisorctl", "stop", "superbird"], ["supervisorctl", "stop", "all"]):
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
            except Exception:
                pass
        for proc in ("qt-superbird-app", "superbird", "supervisord", "webapp"):
            try:
                subprocess.run(["killall", "-9", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        self.start_ui()

    def open_inputs(self):
        print("[4/5] Opening confirmed hardware input nodes...")
        self.fd_map.clear()
        for dev_path, kind, label in (
            (DEV_TOUCH, "touch", "Touchscreen (tlsc6x_dbg)"),
            (DEV_DIAL, "dial", "Rotary Dial (rotary@0)"),
            (DEV_BUTTONS, "buttons", "Hardware Keys (gpio-keys)"),
        ):
            if os.path.exists(dev_path):
                try:
                    fd = os.open(dev_path, os.O_RDONLY | os.O_NONBLOCK)
                    self.fd_map[fd] = kind
                    print(f"      • Attached {label} -> {dev_path}")
                except Exception as e:
                    print(f"      [!] Failed to open {kind} {dev_path}: {e}")

    def toggle_mode(self):
        if self.mode == MODE_BT_MENU:
            self.close_bt_menu()
            return
        if len(self.enabled_modes) <= 1:
            return
        idx = self.enabled_modes.index(self.mode) if self.mode in self.enabled_modes else 0
        self.mode = self.enabled_modes[(idx + 1) % len(self.enabled_modes)]
        if self.mode != MODE_KEYBOARD:
            self.kbd.clear_pressed()
        names = {
            MODE_VERTICAL_PAD: "VERTICAL TRACKPAD (Dial at Top, 480x800)",
            MODE_HORIZONTAL_PAD: "HORIZONTAL TRACKPAD (Landscape 800x480)",
            MODE_KEYBOARD: "HORIZONTAL KEYBOARD (Landscape 800x480)",
        }
        print(f"\n[*] Mode switched -> {names.get(self.mode, self.mode)}\n")
        self.ui_update(mode=self.mode, btn_flash=7)

    def _handle_dial_event(self, ev_type, val):
        if ev_type != EV_REL:
            return
        if self.mode == MODE_KEYBOARD:
            mods = MOD_LEFT_SHIFT if self.kbd.shift else 0
            if self.kbd.ctrl:
                mods |= MOD_LEFT_CTRL
            key = HID_KEY_RIGHT if val > 0 else HID_KEY_LEFT
            print(f"[*] [Dial Turn] -> {'RIGHT' if val > 0 else 'LEFT'} ARROW")
            self.ui_update(btn_flash=6)
            self.bt.send_keyboard(mods, key)
        else:
            wheel_step = -1 if val > 0 else 1
            if self.reverse_dial_scroll:
                wheel_step = -wheel_step
            print(f"[*] [Dial Turn] val={val} -> {'SCROLL UP' if wheel_step > 0 else 'SCROLL DOWN'}")
            self.ui_update(btn_flash=6)
            self.bt.send_mouse(buttons=self.held_mouse_buttons, wheel=wheel_step)

    def _execute_button_action(self, btn_id, btn_cfg, val, is_keyboard=False):
        if not isinstance(btn_cfg, dict):
            return
        used_shift = is_keyboard and self.kbd.shift and bool(btn_cfg.get("shift_action"))
        action = (btn_cfg.get("shift_action") if used_shift else btn_cfg.get("action")) or "none"
        action = str(action).strip().lower()
        if not action or action == "none":
            return

        # Holdable mouse buttons
        if action in MOUSE_BUTTON_BITS:
            bit = MOUSE_BUTTON_BITS[action]
            if val == 1:
                print(f"[*] [Button {btn_id}] -> {action} Down")
                self.held_mouse_buttons |= bit
                self.bt.send_mouse(buttons=self.held_mouse_buttons)
                if btn_id in (1, 2):
                    self.ui_update(left_click=(bit == 0x01), btn_held=btn_id)
                else:
                    self.ui_update(btn_flash=btn_id)
            else:
                print(f"[*] [Button {btn_id}] -> {action} Up")
                self.held_mouse_buttons &= ~bit
                self.bt.send_mouse(buttons=self.held_mouse_buttons)
                if btn_id in (1, 2):
                    self.ui_update(btn_held=None)
            return

        # Non-holdable actions trigger on key-down only
        if val != 1:
            return

        self.ui_update(btn_flash=btn_id)
        if action == "smart_esc_back":
            if self.bt.paired_host_is_phone:
                print(f"[*] [Button {btn_id}] -> Consumer AC Back (Android/Phone)")
                self.bt.send_consumer(CONSUMER_AC_BACK)
            else:
                print(f"[*] [Button {btn_id}] -> ESC (PC)")
                self.bt.send_keyboard(0, HID_KEY_ESC)
        else:
            consumer_usage = parse_consumer_action(action)
            if consumer_usage is not None:
                print(f"[*] [Button {btn_id}] -> Consumer {action} (0x{consumer_usage:04x})")
                self.bt.send_consumer(consumer_usage)
            else:
                combo = parse_key_combo(action)
                if combo:
                    mods, keycode = combo
                    print(f"[*] [Button {btn_id}] -> Key {action} (mods=0x{mods:02x}, code=0x{keycode:02x})")
                    self.bt.send_keyboard(mods, keycode)
                else:
                    print(f"[!] [Button {btn_id}] Unknown configured action: {action!r}")

        if used_shift:
            self.kbd.consume_oneshot_shift()
            self.kbd.sync_ui()

    def _handle_button_event(self, ev_type, code, val):
        if ev_type != EV_KEY:
            return

        if code in (KEY_ESC_BTN, KEY_BACK, KEY_BACKSPACE):
            if val == 1:
                self.toggle_mode()
            return

        is_kbd = self.mode == MODE_KEYBOARD
        mode_btns = self.config.get("buttons", {}).get("keyboard" if is_kbd else "trackpad", {})

        if code in (KEY_ENTER, BTN_0):
            self._execute_button_action(6, mode_btns.get("dial_press", {}), val, is_keyboard=is_kbd)
        elif code == KEY_MUTE_BTN:
            self._execute_button_action(5, mode_btns.get("side", {}), val, is_keyboard=is_kbd)
        elif code == KEY_1:
            self._execute_button_action(1, mode_btns.get("preset1", {}), val, is_keyboard=is_kbd)
        elif code == KEY_2:
            self._execute_button_action(2, mode_btns.get("preset2", {}), val, is_keyboard=is_kbd)
        elif code == KEY_3:
            self._execute_button_action(3, mode_btns.get("preset3", {}), val, is_keyboard=is_kbd)
        elif code == KEY_4:
            self._execute_button_action(4, mode_btns.get("preset4", {}), val, is_keyboard=is_kbd)

    def run(self):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass

        self.stop_stock_services()
        self.bt.restart_bluez_daemon()
        self.bt.setup_bluetooth()
        self.open_inputs()
        self.bt.bind_l2cap_servers()

        last_outbound_attempt = 0.0
        while self.running:
            if not self.bt.is_connected:
                self.bt.check_inbound_connection()
                now = time.time()
                if not self.bt.is_connected and (now - last_outbound_attempt > 2.5):
                    last_outbound_attempt = now
                    self.bt.try_next_outbound()

            try:
                r, _, _ = select.select(list(self.fd_map.keys()), [], [], 0.005)
                for fd in r:
                    dev_kind = self.fd_map.get(fd)
                    try:
                        chunk = os.read(fd, 24 * 32)
                    except (BlockingIOError, OSError):
                        continue
                    if not chunk:
                        continue

                    for ev_type, code, val in parse_evdev_events(chunk):
                        if dev_kind == "touch":
                            self.touch.process_event(ev_type, code, val)
                        elif dev_kind == "dial":
                            self._handle_dial_event(ev_type, val)
                        elif dev_kind == "buttons":
                            self._handle_button_event(ev_type, code, val)

                self.touch.check_timeouts()
            except Exception:
                time.sleep(0.005)
