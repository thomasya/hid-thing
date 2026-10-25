"""
Configuration loader and validator for Car Thing Bluetooth HID
Loads config.json and provides fallback defaults.
"""
import json
import os

DEFAULT_CONFIG_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../config.json"))

DEFAULT_FALLBACK = {
    "system": {
        "device_name": "CarThing-HID",
        "touch_device": "/dev/input/event0",
        "dial_device": "/dev/input/event1",
        "button_device": "/dev/input/event2",
        "framebuffer_device": "/dev/fb0"
    },
    "initial_mode": "vertical_touchpad",
    "vertical_touchpad": {
        "rotation_degrees": 270,
        "mouse": {
            "sensitivity_x": 1.4,
            "sensitivity_y": 1.4,
            "deadzone_radius_px": 3,
            "tap_to_click_enabled": True,
            "tap_max_duration_ms": 180,
            "tap_max_distance_px": 12
        },
        "dial": {
            "action": "scroll_wheel",
            "multiplier": 1
        }
    },
    "horizontal_keyboard": {
        "rotation_degrees": 0,
        "dial": {
            "action": "caret_left_right"
        }
    }
}

def load_config(config_path=None):
    if config_path is None:
        config_path = DEFAULT_CONFIG_PATH

    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                print(f"[+] Loaded configuration from {config_path}")
                return data
        except Exception as e:
            print(f"[!] Error parsing {config_path}: {e}. Using defaults.")

    print("[*] Using built-in default configuration.")
    return DEFAULT_FALLBACK
