import os
import sys
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from carthing_hid.config import DEFAULT_CONFIG  # noqa: E402
from carthing_hid.constants import (  # noqa: E402
    ABS_MT_POSITION_X,
    ABS_MT_POSITION_Y,
    ABS_MT_SLOT,
    ABS_MT_TRACKING_ID,
    BTN_TOUCH,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    MODE_HORIZONTAL_PAD,
    MODE_VERTICAL_PAD,
)
from carthing_hid.touch import TouchEngine  # noqa: E402


class _FakeBT:
    def __init__(self):
        self.is_connected = True
        self.mouse_events = []
        self.ctrl_wheels = []

    def send_mouse(self, buttons=0, dx=0, dy=0, wheel=0):
        self.mouse_events.append((buttons, int(dx), int(dy), int(wheel)))

    def send_ctrl_wheel(self, step):
        self.ctrl_wheels.append(int(step))


class _FakeController:
    def __init__(self, mode=MODE_VERTICAL_PAD):
        self.config = DEFAULT_CONFIG
        self.mode = mode
        self.held_mouse_buttons = 0
        self.bt = _FakeBT()
        self.kbd = None
        self.bt_menu_opened = 0
        self.mode_toggled = 0
        self.ui_updates = []

    def ui_update(self, **kwargs):
        self.ui_updates.append(kwargs)

    def open_bt_menu(self):
        self.bt_menu_opened += 1

    def toggle_mode(self):
        self.mode_toggled += 1


class TestTouchEngine(unittest.TestCase):
    def _send_single_finger(self, engine, x, y):
        engine.process_event(EV_ABS, ABS_MT_SLOT, 0)
        engine.process_event(EV_ABS, ABS_MT_POSITION_X, x)
        engine.process_event(EV_ABS, ABS_MT_POSITION_Y, y)
        engine.process_event(EV_SYN, 0, 0)

    def _lift_all(self, engine):
        engine.process_event(EV_KEY, BTN_TOUCH, 0)
        engine.process_event(EV_SYN, 0, 0)

    def test_vertical_vs_horizontal_cursor_orientation_and_drag_select(self):
        ctrl = _FakeController(mode=MODE_VERTICAL_PAD)
        ctrl.held_mouse_buttons = 0x01  # LCLK held for drag-select
        engine = TouchEngine(ctrl)

        self._send_single_finger(engine, 200, 400)
        self._send_single_finger(engine, 190, 380)  # dx_raw=-10, dy_raw=-20 -> dx=+13, dy=+26
        self.assertEqual(ctrl.bt.mouse_events[-1], (0x01, 13, 26, 0))
        self._lift_all(engine)

        # Horizontal Trackpad orientation: dx = +dy_raw * sens_x, dy = -dx_raw * sens_y
        ctrl_h = _FakeController(mode=MODE_HORIZONTAL_PAD)
        engine_h = TouchEngine(ctrl_h)
        self._send_single_finger(engine_h, 200, 400)
        self._send_single_finger(engine_h, 190, 420)  # dx_raw=-10, dy_raw=+20 -> dx=+26, dy=+13
        self.assertEqual(ctrl_h.bt.mouse_events[-1], (0, 26, 13, 0))

    def test_single_tap_left_click_and_chrome_buttons(self):
        ctrl = _FakeController(mode=MODE_VERTICAL_PAD)
        engine = TouchEngine(ctrl)

        # Quick stationary tap in center of trackpad -> Left Click (0x01 then 0x00)
        with patch("carthing_hid.touch.time.sleep"):
            self._send_single_finger(engine, 240, 400)
            self._lift_all(engine)
        self.assertEqual(ctrl.bt.mouse_events, [(0x01, 0, 0, 0), (0x00, 0, 0, 0)])

        # Tap on bottom-right "BT Devices" button (px=662, py=460 -> raw_y=662, raw_x=19)
        ctrl.bt.mouse_events.clear()
        self._send_single_finger(engine, 19, 662)
        self._lift_all(engine)
        self.assertEqual(ctrl.bt_menu_opened, 1)
        self.assertEqual(ctrl.bt.mouse_events, [])

        # Tap on right-bar "Back" button (px=748, py=359 -> raw_y=748, raw_x=120)
        self._send_single_finger(engine, 120, 748)
        self._lift_all(engine)
        self.assertEqual(ctrl.mode_toggled, 1)
        self.assertEqual(ctrl.bt.mouse_events, [])

    def test_two_finger_tap_right_click_scroll_and_pinch_zoom(self):
        with patch("carthing_hid.touch.time.sleep"):
            # 1. Stationary 2-finger tap -> Right Click (0x02) without stray Left Click!
            ctrl = _FakeController(mode=MODE_VERTICAL_PAD)
            engine = TouchEngine(ctrl)
            for sl, x, y in ((0, 180, 400), (1, 280, 400)):
                engine.process_event(EV_ABS, ABS_MT_SLOT, sl)
                engine.process_event(EV_ABS, ABS_MT_TRACKING_ID, sl)
                engine.process_event(EV_ABS, ABS_MT_POSITION_X, x)
                engine.process_event(EV_ABS, ABS_MT_POSITION_Y, y)
            engine.process_event(EV_SYN, 0, 0)
            self._lift_all(engine)
            self.assertEqual(ctrl.bt.mouse_events, [(0x02, 0, 0, 0), (0x00, 0, 0, 0)])

            # 2. 2-finger parallel multi-frame swipe -> locks "scroll" and emits 1 wheel step
            ctrl2 = _FakeController(mode=MODE_VERTICAL_PAD)
            engine2 = TouchEngine(ctrl2)
            for y in (400, 392, 382):  # realistic multi-frame swipe (+8px, +10px -> 18px total)
                for sl, x in ((0, 180), (1, 280)):
                    engine2.process_event(EV_ABS, ABS_MT_SLOT, sl)
                    engine2.process_event(EV_ABS, ABS_MT_TRACKING_ID, sl)
                    engine2.process_event(EV_ABS, ABS_MT_POSITION_X, x)
                    engine2.process_event(EV_ABS, ABS_MT_POSITION_Y, y)
                engine2.process_event(EV_SYN, 0, 0)
            self._lift_all(engine2)
            self.assertEqual(ctrl2.bt.mouse_events, [(0, 0, 0, 1)])
            self.assertEqual(ctrl2.bt.ctrl_wheels, [])

            # 3. 2-finger multi-frame spread -> locks "pinch" and emits 1 Ctrl+Wheel zoom-in step
            ctrl3 = _FakeController(mode=MODE_VERTICAL_PAD)
            engine3 = TouchEngine(ctrl3)
            for x0, x1 in ((200, 260), (196, 264), (191, 269)):  # dist 60 -> 68 -> 78 (+18px total)
                for sl, x in ((0, x0), (1, x1)):
                    engine3.process_event(EV_ABS, ABS_MT_SLOT, sl)
                    engine3.process_event(EV_ABS, ABS_MT_TRACKING_ID, sl)
                    engine3.process_event(EV_ABS, ABS_MT_POSITION_X, x)
                    engine3.process_event(EV_ABS, ABS_MT_POSITION_Y, 400)
                engine3.process_event(EV_SYN, 0, 0)
            self._lift_all(engine3)
            self.assertEqual(ctrl3.bt.ctrl_wheels, [1])
            self.assertEqual(ctrl3.bt.mouse_events, [])


if __name__ == "__main__":
    unittest.main()
