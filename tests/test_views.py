import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from carthing_hid.config import DEFAULT_CONFIG  # noqa: E402
from carthing_hid.constants import MODE_HORIZONTAL_PAD, MODE_KEYBOARD, MODE_VERTICAL_PAD  # noqa: E402
from carthing_hid.keyboard import build_keyboard_layout  # noqa: E402
from carthing_hid.ui.views import render_bt_menu_view, render_keyboard_view, render_trackpad_view  # noqa: E402


class _MockCanvas:
    def __init__(self):
        self.texts = []
        self.rects = []
        self.circles = []
        self.rotations = []

    def identity(self):
        pass

    def save(self):
        pass

    def restore(self):
        pass

    def translate(self, tx, ty):
        pass

    def rotate(self, radians):
        self.rotations.append(radians)

    def fill_rect(self, x, y, w, h, color):
        self.rects.append((x, y, w, h))

    def rounded_rect(self, x, y, w, h, r, fill_col, stroke_col=None, line_w=1.5):
        self.rects.append((x, y, w, h))

    def circle(self, cx, cy, r, color):
        self.circles.append((cx, cy, r))

    def text(self, x, y, text, color, size=18.0, bold=False, align="left"):
        self.texts.append(text)
        return len(text) * size * 0.5


class TestHUDViews(unittest.TestCase):
    def test_trackpad_views_vertical_and_horizontal(self):
        modes = [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD]
        btn_cfg = DEFAULT_CONFIG["buttons"]["trackpad"]

        c_vert = _MockCanvas()
        render_trackpad_view(
            c_vert,
            "Car Thing HID",
            MODE_VERTICAL_PAD,
            modes,
            btn_cfg,
            connected=True,
            host_name="My-PC",
            action_text="",
            touch_pos=None,
            touch_pos2=None,
            last_touch_pos=None,
            touch_active=False,
            left_click_flash=False,
            active_btn=1,
        )
        self.assertIn("Vertical Trackpad", c_vert.texts)
        self.assertIn("BACK: H-PAD", c_vert.texts)
        self.assertIn("BT Devices", c_vert.texts)
        self.assertIn("BT Connected  •  My-PC", c_vert.texts)

        c_horiz = _MockCanvas()
        render_trackpad_view(
            c_horiz,
            "Car Thing HID",
            MODE_HORIZONTAL_PAD,
            modes,
            btn_cfg,
            connected=True,
            host_name="My-PC",
            action_text="",
            touch_pos=(200, 300),
            touch_pos2=(240, 350),
            last_touch_pos=(200, 300),
            touch_active=True,
            left_click_flash=False,
            active_btn=6,
        )
        self.assertIn("BACK: KEYBD", c_horiz.texts)

    def test_keyboard_view_and_shift_labels(self):
        modes = [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD]
        btn_cfg = DEFAULT_CONFIG["buttons"]["keyboard"]
        keys = build_keyboard_layout()

        c = _MockCanvas()
        render_keyboard_view(
            c,
            "Car Thing HID",
            modes,
            btn_cfg,
            connected=True,
            host_name="My-PC",
            action_text="",
            kbd_keys=keys,
            kbd_state={"shift": True, "shift_locked": True, "symbols": False, "pressed": 0},
            touch_pos=(200, 300),
            touch_active=True,
            active_btn=7,
        )
        self.assertIn("UNDO", c.texts)
        self.assertIn("REDO", c.texts)
        self.assertIn("BACK: V-PAD", c.texts)
        self.assertIn("BT Devices", c.texts)

    def test_bt_menu_view_empty_and_populated(self):
        c_empty = _MockCanvas()
        render_bt_menu_view(c_empty, "Car Thing HID", False, "", "", [], None, False)
        self.assertIn("No Paired Devices", c_empty.texts)
        self.assertIn("Refresh", c_empty.texts)
        self.assertIn("Done", c_empty.texts)

        c_pop = _MockCanvas()
        devs = [
            {"mac": "AA:BB:CC:11:22:33", "name": "My-PC", "is_phone": False, "connected": True},
            {"mac": "DD:EE:FF:44:55:66", "name": "My-Phone", "is_phone": True, "connected": False},
        ]
        render_bt_menu_view(c_pop, "Car Thing HID", True, "My-PC", "Refreshed", devs, (100, 200), True)
        self.assertIn("Disconnect", c_pop.texts)
        self.assertIn("Connect", c_pop.texts)
        self.assertIn("Forget", c_pop.texts)
        self.assertIn("PC", c_pop.texts)
        self.assertIn("PHONE", c_pop.texts)


if __name__ == "__main__":
    unittest.main()
