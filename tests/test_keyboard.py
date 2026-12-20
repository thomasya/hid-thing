import os
import sys
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from carthing_hid.constants import (  # noqa: E402
    HID_KEY_1,
    HID_KEY_A,
    HID_KEY_Q,
    HID_KEY_SLASH,
    MOD_LEFT_CTRL,
    MOD_LEFT_SHIFT,
)
from carthing_hid.keyboard import KeyboardEngine, build_keyboard_layout  # noqa: E402


class TestKeyboardEngine(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.toggled = 0
        self.bt_opened = 0
        self.ui_states = []
        self.kbd = KeyboardEngine(
            send_key=lambda mods, code: self.sent.append((mods, code)),
            on_toggle_mode=lambda: setattr(self, "toggled", self.toggled + 1),
            on_open_bt_menu=lambda: setattr(self, "bt_opened", self.bt_opened + 1),
            on_sync_ui=lambda st, action=None: self.ui_states.append((dict(st), action)),
        )

    def _tap_key_by_label(self, label):
        for k in self.kbd.keys:
            if k["label"] == label:
                x, y, w, h = k["rect"]
                px = x + w // 2
                py = y + h // 2
                raw_x = 479 - py
                raw_y = px
                self.kbd.handle_motion(raw_x, raw_y, is_connected=True)
                self.kbd.handle_release()
                return
        self.fail(f"Key {label!r} not found in layout")

    def test_layout_bounds_and_non_overlapping_keycaps(self):
        keys = build_keyboard_layout()
        main_keys = [k for k in keys if not k.get("footer_btn")]
        self.assertGreaterEqual(len(main_keys), 40)
        for i, k1 in enumerate(main_keys):
            x1, y1, w1, h1 = k1["rect"]
            # Keycaps fit strictly left of the x=720 right dial/back bar and inside y=24..440
            self.assertGreaterEqual(x1, 0)
            self.assertLessEqual(x1 + w1, 714, f"Key {k1['label']} exceeds x=714")
            self.assertGreaterEqual(y1, 24)
            self.assertLessEqual(y1 + h1, 438, f"Key {k1['label']} exceeds y=438")
            for k2 in main_keys[i + 1 :]:
                x2, y2, w2, h2 = k2["rect"]
                overlap = (x1 < x2 + w2) and (x1 + w1 > x2) and (y1 < y2 + h2) and (y1 + h1 > y2)
                self.assertFalse(overlap, f"Overlap between {k1['label']} and {k2['label']}")

    def test_lowercase_oneshot_shift_and_double_tap_latch(self):
        self._tap_key_by_label("Q")
        self.assertEqual(self.sent[-1], (0, HID_KEY_Q))

        # Single tap SHIFT -> uppercase one-shot, then auto-releases
        with patch("carthing_hid.keyboard.time.time", return_value=10.0):
            self._tap_key_by_label("SHIFT")
        self.assertTrue(self.kbd.shift)
        self.assertFalse(self.kbd.shift_locked)
        self._tap_key_by_label("Q")
        self.assertEqual(self.sent[-1], (MOD_LEFT_SHIFT, HID_KEY_Q))
        self.assertFalse(self.kbd.shift)

        # Double tap SHIFT (< 0.45s) -> latches across multiple keys!
        with patch("carthing_hid.keyboard.time.time", return_value=20.0):
            self._tap_key_by_label("SHIFT")
        with patch("carthing_hid.keyboard.time.time", return_value=20.2):
            self._tap_key_by_label("SHIFT")
        self.assertTrue(self.kbd.shift)
        self.assertTrue(self.kbd.shift_locked)

        self._tap_key_by_label("A")
        self._tap_key_by_label("Q")
        self.assertEqual(self.sent[-2:], [(MOD_LEFT_SHIFT, HID_KEY_A), (MOD_LEFT_SHIFT, HID_KEY_Q)])
        self.assertTrue(self.kbd.shift_locked)

        # Single tap while latched -> unlocks cleanly
        with patch("carthing_hid.keyboard.time.time", return_value=25.0):
            self._tap_key_by_label("SHIFT")
        self.assertFalse(self.kbd.shift)
        self.assertFalse(self.kbd.shift_locked)

    def test_symbols_sticky_ctrl_question_mark_and_chrome_buttons(self):
        # '?' in letters mode automatically includes Left Shift
        self._tap_key_by_label("?")
        self.assertEqual(self.sent[-1], (MOD_LEFT_SHIFT, HID_KEY_SLASH))

        # Sticky Ctrl applies once then clears
        self._tap_key_by_label("Ctrl")
        self._tap_key_by_label("A")
        self.assertEqual(self.sent[-1], (MOD_LEFT_CTRL, HID_KEY_A))
        self.assertFalse(self.kbd.ctrl)

        # Symbols mode: 'A' key sends '!' (Shift + 1)
        self._tap_key_by_label("123")
        self.assertTrue(self.kbd.symbols)
        self._tap_key_by_label("A")
        self.assertEqual(self.sent[-1], (MOD_LEFT_SHIFT, HID_KEY_1))

        # Footer/Right-bar chrome buttons
        self._tap_key_by_label("Back")
        self.assertEqual(self.toggled, 1)
        self._tap_key_by_label("BT Devices")
        self.assertEqual(self.bt_opened, 1)


if __name__ == "__main__":
    unittest.main()
