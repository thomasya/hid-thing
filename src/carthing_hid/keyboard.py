"""On-screen QWERTY/123 keyboard layout, hit-testing, and modifier state machine."""

import time

from .constants import (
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
)


def build_keyboard_layout():
    """Build 800x480 landscape keycap geometry (x=8..712, leaving x=720..800 for right Dial/Back bar)."""
    keys = []
    h = 95

    # Row 1: Q..P (10 x 58px, gap 4) + DEL (84px) -> x=8..712
    row1 = [
        ("Q", "1", HID_KEY_Q, HID_KEY_1, 0),
        ("W", "2", HID_KEY_W, HID_KEY_2, 0),
        ("E", "3", HID_KEY_E, HID_KEY_3, 0),
        ("R", "4", HID_KEY_R, HID_KEY_4, 0),
        ("T", "5", HID_KEY_T, HID_KEY_5, 0),
        ("Y", "6", HID_KEY_Y, HID_KEY_6, 0),
        ("U", "7", HID_KEY_U, HID_KEY_7, 0),
        ("I", "8", HID_KEY_I, HID_KEY_8, 0),
        ("O", "9", HID_KEY_O, HID_KEY_9, 0),
        ("P", "0", HID_KEY_P, HID_KEY_0, 0),
        ("DEL", "DEL", HID_KEY_BACKSPACE, HID_KEY_BACKSPACE, 0, 84),
    ]
    x, y = 8, 28
    for item in row1:
        w = item[5] if len(item) > 5 else 58
        keys.append(
            {
                "rect": (x, y, w, h),
                "label": item[0],
                "sym": item[1],
                "key": item[2],
                "sym_key": item[3],
                "sym_mod": item[4],
            }
        )
        x += w + 4

    # Row 2: A..L (9 x 60px, gap 4, staggered) + ENTER (116px) -> x=20..712
    row2 = [
        ("A", "!", HID_KEY_A, HID_KEY_1, MOD_LEFT_SHIFT),
        ("S", "@", HID_KEY_S, HID_KEY_2, MOD_LEFT_SHIFT),
        ("D", "#", HID_KEY_D, HID_KEY_3, MOD_LEFT_SHIFT),
        ("F", "$", HID_KEY_F, HID_KEY_4, MOD_LEFT_SHIFT),
        ("G", "%", HID_KEY_G, HID_KEY_5, MOD_LEFT_SHIFT),
        ("H", "^", HID_KEY_H, HID_KEY_6, MOD_LEFT_SHIFT),
        ("J", "&", HID_KEY_J, HID_KEY_7, MOD_LEFT_SHIFT),
        ("K", "*", HID_KEY_K, HID_KEY_8, MOD_LEFT_SHIFT),
        ("L", "(", HID_KEY_L, HID_KEY_9, MOD_LEFT_SHIFT),
        ("ENTER", "ENTER", HID_KEY_ENTER, HID_KEY_ENTER, 0, 116),
    ]
    x, y = 20, 131
    for item in row2:
        w = item[5] if len(item) > 5 else 60
        keys.append(
            {
                "rect": (x, y, w, h),
                "label": item[0],
                "sym": item[1],
                "key": item[2],
                "sym_key": item[3],
                "sym_mod": item[4],
            }
        )
        x += w + 4

    # Row 3: SHIFT (84px) + Z..M , . ? (10 x 58px, gap 4) -> x=8..712
    y = 234
    keys.append({"rect": (8, y, 84, h), "label": "SHIFT", "sym": "SHIFT", "action": "toggle_shift"})
    row3 = [
        ("Z", ")", HID_KEY_Z, HID_KEY_0, MOD_LEFT_SHIFT),
        ("X", "-", HID_KEY_X, HID_KEY_MINUS, 0),
        ("C", "+", HID_KEY_C, HID_KEY_EQUAL, MOD_LEFT_SHIFT),
        ("V", "=", HID_KEY_V, HID_KEY_EQUAL, 0),
        ("B", "[", HID_KEY_B, HID_KEY_LEFTBRACE, 0),
        ("N", "]", HID_KEY_N, HID_KEY_RIGHTBRACE, 0),
        ("M", ";", HID_KEY_M, HID_KEY_SEMICOLON, 0),
        (",", ":", HID_KEY_COMMA, HID_KEY_SEMICOLON, MOD_LEFT_SHIFT),
        (".", '"', HID_KEY_DOT, HID_KEY_APOSTROPHE, MOD_LEFT_SHIFT),
        ("?", "/", HID_KEY_SLASH, HID_KEY_SLASH, 0),
    ]
    x = 96
    for item in row3:
        keys.append(
            {
                "rect": (x, y, 58, h),
                "label": item[0],
                "sym": item[1],
                "key": item[2],
                "sym_key": item[3],
                "sym_mod": item[4],
            }
        )
        x += 62

    # Row 4: Modifiers + Space + Inverted-T Arrows -> x=8..712
    y = 337
    keys.append({"rect": (8, y, 58, h), "label": "123", "sym": "ABC", "action": "toggle_sym"})
    keys.append({"rect": (70, y, 48, h), "label": "Ctrl", "sym": "Ctrl", "action": "toggle_ctrl"})
    keys.append({"rect": (122, y, 44, h), "label": "Alt", "sym": "Alt", "action": "toggle_alt"})
    keys.append(
        {
            "rect": (170, y, 224, h),
            "label": "Space",
            "sym": "Space",
            "key": HID_KEY_SPACE,
            "sym_key": HID_KEY_SPACE,
            "sym_mod": 0,
        }
    )
    keys.append({"rect": (398, y, 44, h), "label": "Win", "sym": "Win", "action": "toggle_gui"})
    keys.append(
        {
            "rect": (446, y, 48, h),
            "label": "Tab",
            "sym": "Tab",
            "key": HID_KEY_TAB,
            "sym_key": HID_KEY_TAB,
            "sym_mod": 0,
        }
    )

    # Inverted-T Arrow Cluster -> x=518..712
    for rect, lbl, code in (
        ((584, y, 62, 45), "↑", HID_KEY_UP),
        ((518, y + 50, 62, 45), "←", HID_KEY_LEFT),
        ((584, y + 50, 62, 45), "↓", HID_KEY_DOWN),
        ((650, y + 50, 62, 45), "→", HID_KEY_RIGHT),
    ):
        keys.append({"rect": rect, "label": lbl, "sym": lbl, "key": code, "sym_key": code, "sym_mod": 0})

    # Shared chrome hitboxes (Right bar Back button & Bottom bar BT Devices button)
    keys.append(
        {
            "rect": (720, 286, 78, 146),
            "label": "Back",
            "sym": "Back",
            "action": "toggle_mode",
            "footer_btn": True,
        }
    )
    keys.append(
        {
            "rect": (610, 448, 104, 24),
            "label": "BT Devices",
            "sym": "BT Devices",
            "action": "open_bt_menu",
            "footer_btn": True,
        }
    )
    return keys


class KeyboardEngine:
    """Manages on-screen keyboard hit-testing, sticky modifiers, and double-tap Shift latch."""

    def __init__(self, send_key, on_toggle_mode, on_open_bt_menu, on_sync_ui):
        self.keys = build_keyboard_layout()
        self.send_key = send_key
        self.on_toggle_mode = on_toggle_mode
        self.on_open_bt_menu = on_open_bt_menu
        self.on_sync_ui = on_sync_ui

        self.shift = False
        self.shift_locked = False
        self.last_shift_tap_time = 0.0
        self.symbols = False
        self.ctrl = False
        self.alt = False
        self.gui = False
        self.pressed_idx = None

    def ui_state(self):
        return {
            "shift": self.shift,
            "shift_locked": self.shift_locked,
            "symbols": self.symbols,
            "ctrl": self.ctrl,
            "alt": self.alt,
            "gui": self.gui,
            "pressed": self.pressed_idx,
        }

    def sync_ui(self, action=None):
        self.on_sync_ui(self.ui_state(), action=action)

    def clear_pressed(self):
        self.pressed_idx = None

    def consume_oneshot_shift(self):
        if not self.shift_locked:
            self.shift = False

    def hit_test(self, raw_x, raw_y, is_connected):
        # Landscape 800x480: px = raw_y (0..799), py = 479 - raw_x (0..479)
        px = raw_y
        py = 479 - raw_x
        for idx, k in enumerate(self.keys):
            if k.get("only_connected") and not is_connected:
                continue
            x, y, w, h = k["rect"]
            if x <= px <= x + w and y <= py <= y + h:
                return idx
        return None

    def handle_motion(self, raw_x, raw_y, is_connected):
        idx = self.hit_test(raw_x, raw_y, is_connected)
        if idx != self.pressed_idx:
            lbl = self.keys[idx]["label"] if idx is not None else "NONE"
            print(f"[*] [Kbd Touch] Raw=({raw_x}, {raw_y}) -> Kbd=({raw_y}, {479 - raw_x}) -> {lbl}", flush=True)
            self.pressed_idx = idx
            self.sync_ui()

    def handle_release(self):
        idx = self.pressed_idx
        self.pressed_idx = None
        if idx is not None:
            self._fire_key(idx)
        else:
            self.sync_ui()

    def _fire_key(self, idx):
        k = self.keys[idx]
        action = k.get("action")
        if action == "toggle_shift":
            now = time.time()
            if self.shift_locked:
                self.shift = False
                self.shift_locked = False
                self.sync_ui(action="Shift Off")
            elif self.shift and (now - self.last_shift_tap_time < 0.45):
                self.shift = True
                self.shift_locked = True
                self.sync_ui(action="Shift Locked")
            elif self.shift:
                self.shift = False
                self.shift_locked = False
                self.sync_ui(action="Shift Off")
            else:
                self.shift = True
                self.shift_locked = False
                self.sync_ui(action="Shift On")
            self.last_shift_tap_time = now
            return
        if action == "toggle_sym":
            self.symbols = not self.symbols
            self.sync_ui(action="SYMBOLS" if self.symbols else "LETTERS")
            return
        if action == "toggle_ctrl":
            self.ctrl = not self.ctrl
            self.sync_ui(action="CTRL ON" if self.ctrl else "CTRL OFF")
            return
        if action == "toggle_alt":
            self.alt = not self.alt
            self.sync_ui(action="ALT ON" if self.alt else "ALT OFF")
            return
        if action == "toggle_gui":
            self.gui = not self.gui
            self.sync_ui(action="WIN ON" if self.gui else "WIN OFF")
            return
        if action == "toggle_mode":
            self.on_toggle_mode()
            return
        if action == "open_bt_menu":
            self.on_open_bt_menu()
            return

        mods = 0
        if self.ctrl:
            mods |= MOD_LEFT_CTRL
        if self.shift:
            mods |= MOD_LEFT_SHIFT
        if self.alt:
            mods |= MOD_LEFT_ALT
        if self.gui:
            mods |= MOD_LEFT_GUI

        if self.symbols:
            keycode = k.get("sym_key", 0)
            mods |= k.get("sym_mod", 0)
            lbl = k.get("sym", k["label"])
        else:
            keycode = k.get("key", 0)
            if k["label"] == "?":
                mods |= MOD_LEFT_SHIFT
            lbl = k["label"]
            if len(lbl) == 1 and lbl.isalpha():
                lbl = lbl.upper() if self.shift else lbl.lower()

        if keycode:
            print(f"[*] [Key] {lbl} (mods=0x{mods:02x}, code=0x{keycode:02x})")
            self.send_key(mods, keycode)

        self.consume_oneshot_shift()
        self.ctrl = False
        self.alt = False
        self.gui = False
        self.sync_ui(action=f"Key: {lbl}")
