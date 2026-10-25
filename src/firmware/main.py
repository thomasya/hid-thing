#!/usr/bin/env python3
"""
Spotify Car Thing Bluetooth HID Controller - Master Daemon (Zero Dependencies)
Runs on pure standard Python 3.7.7 without any pip or external C packages!
"""
import sys
import time
from config_loader import load_config
from hid.bt_server import BluetoothHIDServer
from hid.descriptor import (
    build_mouse_report, build_keyboard_report, build_consumer_report,
    HID_KEY_ENTER, HID_KEY_LEFT, HID_KEY_RIGHT,
    CONSUMER_PLAY_PAUSE, CONSUMER_MUTE
)
from input.evdev_reader import PureInputReader, EV_KEY, EV_REL
from input.touchpad_engine import TouchpadEngine
from input.keyboard_engine import KeyboardEngine

MODE_VERTICAL_TOUCHPAD   = "vertical_touchpad"
MODE_HORIZONTAL_KEYBOARD = "horizontal_keyboard"

KEY_BACK      = 158
KEY_BACKSPACE = 14
KEY_ENTER     = 28
BTN_0         = 256
KEY_1         = 2
KEY_2         = 3
KEY_3         = 4
KEY_4         = 5

class CarThingHIDDaemon:
    def __init__(self):
        print("=" * 65)
        print(" Spotify Car Thing Bluetooth HID Controller Daemon (Zero-Dependency)")
        print("=" * 65)

        self.config = load_config()
        self.active_mode = self.config.get("initial_mode", MODE_VERTICAL_TOUCHPAD)

        # 1. Initialize Bluetooth HID Server (L2CAP sockets on PSM 17 & 19)
        self.bt_server = BluetoothHIDServer()
        self.bt_server.start_listening_loop()

        # 2. Initialize Input Engines
        vert_cfg = self.config.get("vertical_touchpad", {})
        horiz_cfg = self.config.get("horizontal_keyboard", {})

        self.touchpad_engine = TouchpadEngine(
            vert_cfg,
            on_mouse_event=self._send_mouse,
            on_mode_toggle=self.toggle_mode
        )

        self.keyboard_engine = KeyboardEngine(
            horiz_cfg,
            on_keyboard_event=self._send_keyboard,
            on_mode_toggle=self.toggle_mode
        )

        # 3. Initialize Zero-Dependency Hardware Event Poller
        sys_cfg = self.config.get("system", {})
        input_paths = {
            "touch": sys_cfg.get("touch_device", "/dev/input/event0"),
            "dial": sys_cfg.get("dial_device", "/dev/input/event1"),
            "button": sys_cfg.get("button_device", "/dev/input/event2")
        }
        self.input_reader = PureInputReader(input_paths, on_event_callback=self._handle_hardware_event)
        self.input_reader.start()

        self._running = True

    def toggle_mode(self):
        """Switches between Vertical Touchpad (Dial on top) and Horizontal Keyboard."""
        if self.active_mode == MODE_VERTICAL_TOUCHPAD:
            self.active_mode = MODE_HORIZONTAL_KEYBOARD
            print("[*] Mode changed -> HORIZONTAL ON-SCREEN KEYBOARD (800x480)")
        else:
            self.active_mode = MODE_VERTICAL_TOUCHPAD
            print("[*] Mode changed -> VERTICAL TOUCHPAD (Dial at Top, 480x800)")

    def _send_mouse(self, buttons: int, dx: int, dy: int, wheel: int):
        packet = build_mouse_report(buttons, dx, dy, wheel)
        self.bt_server.send_report(packet)

    def _send_keyboard(self, modifiers: int, keycodes: list):
        packet = build_keyboard_report(modifiers, keycodes)
        self.bt_server.send_report(packet)

    def _send_consumer(self, code: int):
        packet = build_consumer_report(code)
        self.bt_server.send_report(packet)
        time.sleep(0.015)
        self.bt_server.send_report(build_consumer_report(0))

    def _handle_hardware_event(self, source_name: str, event):
        """Dispatches raw events from touch, rotary encoder, and buttons."""
        if source_name == "touch":
            if self.active_mode == MODE_VERTICAL_TOUCHPAD:
                self.touchpad_engine.handle_touch_event(event)
            else:
                self.keyboard_engine.handle_touch_event(event)

        elif source_name == "dial":
            self._handle_dial_event(event)

        elif source_name == "button":
            self._handle_button_event(event)

    def _handle_dial_event(self, event):
        """Handles rotary encoder rotation and dial press."""
        # Rotation event
        if event.type == EV_REL:
            delta = event.value
            if self.active_mode == MODE_VERTICAL_TOUCHPAD:
                # Vertical Mode: Scroll wheel
                self._send_mouse(0, 0, 0, delta)
            else:
                # Keyboard Mode: Caret left/right navigation
                key = HID_KEY_RIGHT if delta > 0 else HID_KEY_LEFT
                self._send_keyboard(0, [key])
                time.sleep(0.02)
                self._send_keyboard(0, [])

        # Dial Push event
        elif event.type == EV_KEY:
            if event.code in (KEY_ENTER, BTN_0):
                if self.active_mode == MODE_VERTICAL_TOUCHPAD:
                    btn = 0x04 if event.value == 1 else 0x00
                    self._send_mouse(btn, 0, 0, 0)
                else:
                    if event.value == 1:
                        self._send_keyboard(0, [HID_KEY_ENTER])
                    else:
                        self._send_keyboard(0, [])

    def _handle_button_event(self, event):
        """Handles physical preset buttons (1-4) and back button."""
        if event.type != EV_KEY or event.value != 1:
            return

        # Back button toggles mode
        if event.code in (KEY_BACK, KEY_BACKSPACE):
            self.toggle_mode()
            return

        # Top preset buttons 1 to 4
        if event.code == KEY_1:
            self._send_mouse(0x01, 0, 0, 0)
            time.sleep(0.02)
            self._send_mouse(0x00, 0, 0, 0)
        elif event.code == KEY_2:
            self._send_mouse(0x02, 0, 0, 0)
            time.sleep(0.02)
            self._send_mouse(0x00, 0, 0, 0)
        elif event.code == KEY_3:
            self._send_consumer(CONSUMER_PLAY_PAUSE)
        elif event.code == KEY_4:
            self._send_consumer(CONSUMER_MUTE)

    def run(self):
        """Main event loop."""
        print("[+] Car Thing Bluetooth HID daemon running. Ready for Bluetooth connections!")
        try:
            while self._running:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n[*] Stopping Car Thing HID daemon...")
            self.stop()

    def stop(self):
        self._running = False
        self.input_reader.stop()
        self.bt_server.stop()
        sys.exit(0)

if __name__ == "__main__":
    daemon = CarThingHIDDaemon()
    daemon.run()
