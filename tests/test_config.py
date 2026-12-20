import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from carthing_hid.config import (  # noqa: E402
    DEFAULT_CONFIG,
    load_config,
    merge_config,
    parse_consumer_action,
    parse_key_combo,
    resolve_enabled_modes,
)
from carthing_hid.constants import (  # noqa: E402
    CONSUMER_AC_BACK,
    CONSUMER_VOL_UP,
    HID_KEY_C,
    HID_KEY_ESC,
    HID_KEY_S,
    HID_KEY_T,
    MOD_LEFT_CTRL,
    MOD_LEFT_GUI,
    MOD_LEFT_SHIFT,
    MODE_HORIZONTAL_PAD,
    MODE_KEYBOARD,
    MODE_VERTICAL_PAD,
)


class TestConfigModule(unittest.TestCase):
    def test_resolve_enabled_modes_dict_and_fallback(self):
        self.assertEqual(
            resolve_enabled_modes(DEFAULT_CONFIG["modes"]),
            [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD],
        )
        self.assertEqual(
            resolve_enabled_modes({"vertical_touchpad": False, "horizontal_touchpad": True, "keyboard": True}),
            [MODE_HORIZONTAL_PAD, MODE_KEYBOARD],
        )
        # All-false or invalid safely falls back to all 3 modes
        self.assertEqual(
            resolve_enabled_modes({"vertical_touchpad": False, "horizontal_touchpad": False, "keyboard": False}),
            [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD],
        )
        self.assertEqual(resolve_enabled_modes(["keyboard", "vertical"]), [MODE_KEYBOARD, MODE_VERTICAL_PAD])

    def test_parse_key_combo_standard_and_extended(self):
        self.assertEqual(parse_key_combo("esc"), (0, HID_KEY_ESC))
        self.assertEqual(parse_key_combo("ctrl+c"), (MOD_LEFT_CTRL, HID_KEY_C))
        self.assertEqual(parse_key_combo("CTRL + SHIFT + T"), (MOD_LEFT_CTRL | MOD_LEFT_SHIFT, HID_KEY_T))
        self.assertEqual(parse_key_combo("win+shift+s"), (MOD_LEFT_GUI | MOD_LEFT_SHIFT, HID_KEY_S))
        self.assertEqual(parse_key_combo("f24"), (0, 0x73))
        self.assertEqual(parse_key_combo("rctrl+kp_enter"), (0x10, 0x58))
        self.assertEqual(parse_key_combo("ctrl+key:0x68"), (MOD_LEFT_CTRL, 0x68))
        self.assertIsNone(parse_key_combo(""))
        self.assertIsNone(parse_key_combo("not_a_key"))
        self.assertIsNone(parse_key_combo("key:0x999"))

    def test_parse_consumer_action(self):
        self.assertEqual(parse_consumer_action("vol_up"), CONSUMER_VOL_UP)
        self.assertEqual(parse_consumer_action("ac_back"), CONSUMER_AC_BACK)
        self.assertEqual(parse_consumer_action("brightness_up"), 0x006F)
        self.assertEqual(parse_consumer_action("consumer:0x0223"), 0x0223)
        self.assertIsNone(parse_consumer_action("consumer:0x9999"))
        self.assertIsNone(parse_consumer_action("ctrl+c"))

    def test_load_config_partial_and_malformed_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            nested = os.path.join(tmp, "sub")
            os.makedirs(nested)
            cfg_path = os.path.join(nested, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "device_name": "Custom Thing",
                        "modes": {"vertical_touchpad": False, "horizontal_touchpad": False, "keyboard": True},
                        "touchpad": {"sensitivity_x": 2.1},
                    },
                    f,
                )
            cfg = load_config(nested)
            self.assertEqual(cfg["device_name"], "Custom Thing")
            self.assertEqual(cfg["enabled_modes"], [MODE_KEYBOARD])
            self.assertAlmostEqual(cfg["touchpad"]["sensitivity_x"], 2.1)
            # Unspecified fields remain preserved from defaults
            self.assertAlmostEqual(cfg["touchpad"]["sensitivity_y"], 1.3)
            self.assertEqual(cfg["buttons"]["trackpad"]["preset1"]["action"], "mouse_left")

            # Malformed JSON falls back gracefully without crashing
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("{invalid json")
            fallback = load_config(nested)
            self.assertEqual(len(fallback["enabled_modes"]), 3)

    def test_merge_config_live_update(self):
        merged = merge_config({"modes": {"vertical_touchpad": True, "horizontal_touchpad": False, "keyboard": False}})
        self.assertEqual(merged["enabled_modes"], [MODE_VERTICAL_PAD])


if __name__ == "__main__":
    unittest.main()
