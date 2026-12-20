"""User configuration loader, defaults, mode mapping, and button action parser."""

import copy
import json
import os

from .constants import (
    CONSUMER_AC_BACK,
    CONSUMER_VOL_DOWN,
    CONSUMER_VOL_UP,
    HID_KEY_0,
    HID_KEY_1,
    HID_KEY_2,
    HID_KEY_3,
    HID_KEY_4,
    HID_KEY_5,
    HID_KEY_6,
    HID_KEY_7,
    HID_KEY_8,
    HID_KEY_9,
    HID_KEY_A,
    HID_KEY_APOSTROPHE,
    HID_KEY_B,
    HID_KEY_BACKSPACE,
    HID_KEY_C,
    HID_KEY_COMMA,
    HID_KEY_D,
    HID_KEY_DOT,
    HID_KEY_DOWN,
    HID_KEY_E,
    HID_KEY_ENTER,
    HID_KEY_EQUAL,
    HID_KEY_ESC,
    HID_KEY_F,
    HID_KEY_G,
    HID_KEY_H,
    HID_KEY_I,
    HID_KEY_J,
    HID_KEY_K,
    HID_KEY_L,
    HID_KEY_LEFT,
    HID_KEY_LEFTBRACE,
    HID_KEY_M,
    HID_KEY_MINUS,
    HID_KEY_N,
    HID_KEY_O,
    HID_KEY_P,
    HID_KEY_Q,
    HID_KEY_R,
    HID_KEY_RIGHT,
    HID_KEY_RIGHTBRACE,
    HID_KEY_S,
    HID_KEY_SEMICOLON,
    HID_KEY_SLASH,
    HID_KEY_SPACE,
    HID_KEY_T,
    HID_KEY_TAB,
    HID_KEY_U,
    HID_KEY_UP,
    HID_KEY_V,
    HID_KEY_W,
    HID_KEY_X,
    HID_KEY_Y,
    HID_KEY_Z,
    MOD_LEFT_ALT,
    MOD_LEFT_CTRL,
    MOD_LEFT_GUI,
    MOD_LEFT_SHIFT,
    MODE_HORIZONTAL_PAD,
    MODE_KEYBOARD,
    MODE_VERTICAL_PAD,
)

# Consumer Control usage IDs available for custom button mappings (Report ID 3, 0x0000..0x03FF)
CONSUMER_ACTIONS = {
    "vol_up": CONSUMER_VOL_UP,
    "vol_down": CONSUMER_VOL_DOWN,
    "mute": 0x00E2,
    "play_pause": 0x00CD,
    "stop": 0x00B7,
    "next_track": 0x00B5,
    "prev_track": 0x00B6,
    "fast_forward": 0x00B3,
    "rewind": 0x00B4,
    "brightness_up": 0x006F,
    "brightness_down": 0x0070,
    "ac_search": 0x0221,
    "ac_home": 0x0223,
    "ac_back": CONSUMER_AC_BACK,
    "ac_forward": 0x0225,
    "ac_refresh": 0x0227,
    "ac_bookmarks": 0x022A,
    "email": 0x018A,
    "calculator": 0x0192,
    "browser": 0x0196,
    "sleep": 0x0032,
}

MOUSE_BUTTON_BITS = {
    "mouse_left": 0x01,
    "mouse_right": 0x02,
    "mouse_middle": 0x04,
}

MODE_NAME_TO_ID = {
    "vertical_touchpad": MODE_VERTICAL_PAD,
    "vertical": MODE_VERTICAL_PAD,
    "vertical_dial_top": MODE_VERTICAL_PAD,
    "horizontal_touchpad": MODE_HORIZONTAL_PAD,
    "horizontal_pad": MODE_HORIZONTAL_PAD,
    "keyboard": MODE_KEYBOARD,
    "horizontal": MODE_KEYBOARD,
}

MODE_SHORT_LABEL = {
    MODE_VERTICAL_PAD: "V-TRACKPAD",
    MODE_HORIZONTAL_PAD: "H-TRACKPAD",
    MODE_KEYBOARD: "KEYBOARD",
}

MODIFIER_MAP = {
    "ctrl": MOD_LEFT_CTRL,
    "control": MOD_LEFT_CTRL,
    "lctrl": MOD_LEFT_CTRL,
    "shift": MOD_LEFT_SHIFT,
    "lshift": MOD_LEFT_SHIFT,
    "alt": MOD_LEFT_ALT,
    "lalt": MOD_LEFT_ALT,
    "win": MOD_LEFT_GUI,
    "gui": MOD_LEFT_GUI,
    "meta": MOD_LEFT_GUI,
    "cmd": MOD_LEFT_GUI,
    "lwin": MOD_LEFT_GUI,
    "rctrl": 0x10,
    "rshift": 0x20,
    "ralt": 0x40,
    "altgr": 0x40,
    "rwin": 0x80,
    "rgui": 0x80,
    "rmeta": 0x80,
    "rcmd": 0x80,
}

KEY_NAME_MAP = {
    "a": HID_KEY_A,
    "b": HID_KEY_B,
    "c": HID_KEY_C,
    "d": HID_KEY_D,
    "e": HID_KEY_E,
    "f": HID_KEY_F,
    "g": HID_KEY_G,
    "h": HID_KEY_H,
    "i": HID_KEY_I,
    "j": HID_KEY_J,
    "k": HID_KEY_K,
    "l": HID_KEY_L,
    "m": HID_KEY_M,
    "n": HID_KEY_N,
    "o": HID_KEY_O,
    "p": HID_KEY_P,
    "q": HID_KEY_Q,
    "r": HID_KEY_R,
    "s": HID_KEY_S,
    "t": HID_KEY_T,
    "u": HID_KEY_U,
    "v": HID_KEY_V,
    "w": HID_KEY_W,
    "x": HID_KEY_X,
    "y": HID_KEY_Y,
    "z": HID_KEY_Z,
    "1": HID_KEY_1,
    "2": HID_KEY_2,
    "3": HID_KEY_3,
    "4": HID_KEY_4,
    "5": HID_KEY_5,
    "6": HID_KEY_6,
    "7": HID_KEY_7,
    "8": HID_KEY_8,
    "9": HID_KEY_9,
    "0": HID_KEY_0,
    "enter": HID_KEY_ENTER,
    "return": HID_KEY_ENTER,
    "esc": HID_KEY_ESC,
    "escape": HID_KEY_ESC,
    "backspace": HID_KEY_BACKSPACE,
    "bs": HID_KEY_BACKSPACE,
    "del": HID_KEY_BACKSPACE,
    "tab": HID_KEY_TAB,
    "space": HID_KEY_SPACE,
    "minus": HID_KEY_MINUS,
    "-": HID_KEY_MINUS,
    "equal": HID_KEY_EQUAL,
    "=": HID_KEY_EQUAL,
    "leftbrace": HID_KEY_LEFTBRACE,
    "[": HID_KEY_LEFTBRACE,
    "rightbrace": HID_KEY_RIGHTBRACE,
    "]": HID_KEY_RIGHTBRACE,
    "backslash": 0x31,
    "\\": 0x31,
    "semicolon": HID_KEY_SEMICOLON,
    ";": HID_KEY_SEMICOLON,
    "apostrophe": HID_KEY_APOSTROPHE,
    "'": HID_KEY_APOSTROPHE,
    "grave": 0x35,
    "tilde": 0x35,
    "`": 0x35,
    "comma": HID_KEY_COMMA,
    ",": HID_KEY_COMMA,
    "dot": HID_KEY_DOT,
    "period": HID_KEY_DOT,
    ".": HID_KEY_DOT,
    "slash": HID_KEY_SLASH,
    "/": HID_KEY_SLASH,
    "capslock": 0x39,
    "f1": 0x3A,
    "f2": 0x3B,
    "f3": 0x3C,
    "f4": 0x3D,
    "f5": 0x3E,
    "f6": 0x3F,
    "f7": 0x40,
    "f8": 0x41,
    "f9": 0x42,
    "f10": 0x43,
    "f11": 0x44,
    "f12": 0x45,
    "printscreen": 0x46,
    "prtsc": 0x46,
    "scrolllock": 0x47,
    "pause": 0x48,
    "insert": 0x49,
    "ins": 0x49,
    "home": 0x4A,
    "pageup": 0x4B,
    "pgup": 0x4B,
    "delete": 0x4C,
    "end": 0x4D,
    "pagedown": 0x4E,
    "pgdn": 0x4E,
    "right": HID_KEY_RIGHT,
    "left": HID_KEY_LEFT,
    "down": HID_KEY_DOWN,
    "up": HID_KEY_UP,
    "numlock": 0x53,
    "kp_divide": 0x54,
    "kp_multiply": 0x55,
    "kp_minus": 0x56,
    "kp_plus": 0x57,
    "kp_enter": 0x58,
    "kp1": 0x59,
    "kp2": 0x5A,
    "kp3": 0x5B,
    "kp4": 0x5C,
    "kp5": 0x5D,
    "kp6": 0x5E,
    "kp7": 0x5F,
    "kp8": 0x60,
    "kp9": 0x61,
    "kp0": 0x62,
    "kp_dot": 0x63,
    "menu": 0x65,
    "apps": 0x65,
    "f13": 0x68,
    "f14": 0x69,
    "f15": 0x6A,
    "f16": 0x6B,
    "f17": 0x6C,
    "f18": 0x6D,
    "f19": 0x6E,
    "f20": 0x6F,
    "f21": 0x70,
    "f22": 0x71,
    "f23": 0x72,
    "f24": 0x73,
}

DEFAULT_CONFIG = {
    "device_name": "Car Thing HID",
    "modes": {
        "vertical_touchpad": True,
        "horizontal_touchpad": True,
        "keyboard": True,
    },
    "touchpad": {
        "sensitivity_x": 1.3,
        "sensitivity_y": 1.3,
        "deadzone_px": 1,
        "reverse_dial_scroll": False,
        "pinch_step_px": 18.0,
        "scroll_step_px": 20.0,
    },
    "buttons": {
        "trackpad": {
            "preset1": {"label": "LCLK", "action": "mouse_left"},
            "preset2": {"label": "RCLK", "action": "mouse_right"},
            "preset3": {"label": "VOL-", "action": "vol_down"},
            "preset4": {"label": "VOL+", "action": "vol_up"},
            "side": {"label": "ESC", "action": "smart_esc_back"},
            "dial_press": {"action": "mouse_middle"},
        },
        "keyboard": {
            "preset1": {"label": "COPY", "action": "ctrl+c", "shift_label": "UNDO", "shift_action": "ctrl+z"},
            "preset2": {"label": "PASTE", "action": "ctrl+v", "shift_label": "REDO", "shift_action": "ctrl+y"},
            "preset3": {"label": "VOL-", "action": "vol_down"},
            "preset4": {"label": "VOL+", "action": "vol_up"},
            "side": {"label": "ESC", "action": "smart_esc_back"},
            "dial_press": {"action": "enter"},
        },
    },
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    if not isinstance(override, dict):
        return out
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def resolve_enabled_modes(raw_modes):
    """Map user mode config (dict of mode->bool or list of names) to deduplicated internal mode IDs."""
    modes = []
    if isinstance(raw_modes, dict):
        for item, enabled in raw_modes.items():
            if not enabled or not isinstance(item, str):
                continue
            mid = MODE_NAME_TO_ID.get(item.strip().lower())
            if mid and mid not in modes:
                modes.append(mid)
    elif isinstance(raw_modes, list):
        for item in raw_modes:
            if not isinstance(item, str):
                continue
            mid = MODE_NAME_TO_ID.get(item.strip().lower())
            if mid and mid not in modes:
                modes.append(mid)
    return modes or [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD]


def parse_consumer_action(action_str):
    """Resolve a named consumer action or raw 'consumer:0xNNNN' usage ID (0x0000..0x03FF)."""
    if not isinstance(action_str, str):
        return None
    s = action_str.strip().lower()
    if s in CONSUMER_ACTIONS:
        return CONSUMER_ACTIONS[s]
    if s.startswith("consumer:"):
        try:
            val = int(s.split(":", 1)[1].strip(), 0)
            if 0 <= val <= 0x03FF:
                return val
        except ValueError:
            return None
    return None


def parse_key_combo(action_str):
    """Parse a key combo like 'ctrl+shift+t', 'f13', or 'ctrl+key:0x68' into (modifiers, hid_keycode)."""
    if not isinstance(action_str, str):
        return None
    parts = [p.strip().lower() for p in action_str.split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    keycode = 0
    for p in parts:
        if p in MODIFIER_MAP:
            mods |= MODIFIER_MAP[p]
        elif p in KEY_NAME_MAP:
            keycode = KEY_NAME_MAP[p]
        elif p.startswith("key:"):
            try:
                val = int(p.split(":", 1)[1].strip(), 0)
                if 0 <= val <= 0xE7:
                    keycode = val
                else:
                    return None
            except ValueError:
                return None
        else:
            return None
    if keycode == 0 and mods == 0:
        return None
    return mods, keycode


def merge_config(override_dict, base_cfg=None):
    """Merge an override dict onto base_cfg (or DEFAULT_CONFIG) and resolve enabled_modes."""
    cfg = _deep_merge(base_cfg if isinstance(base_cfg, dict) else DEFAULT_CONFIG, override_dict)
    cfg["enabled_modes"] = resolve_enabled_modes(cfg.get("modes"))
    return cfg


def load_config(base_dir):
    """Load config.json from base_dir (or repo root), merging safely onto DEFAULT_CONFIG."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        os.path.join(base_dir, "config.json"),
        os.path.join(os.path.dirname(base_dir), "config.json"),
        os.path.join(repo_root, "config.json"),
        "/var/lib/carthing-hid/config.json",
    ]
    loaded_path = None
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    user_cfg = json.load(f)
                cfg = _deep_merge(cfg, user_cfg)
                loaded_path = path
                break
            except Exception as e:
                print(f"      [!] Failed to parse {path} ({e}); using defaults.", flush=True)

    cfg["enabled_modes"] = resolve_enabled_modes(cfg.get("modes"))
    if loaded_path:
        print(f"      • Loaded user config -> {loaded_path} (modes={cfg['enabled_modes']})", flush=True)
    else:
        print(f"      • Using default config (modes={cfg['enabled_modes']})", flush=True)
    return cfg
