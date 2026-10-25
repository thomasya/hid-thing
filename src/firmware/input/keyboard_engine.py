"""
On-Screen Keyboard Engine for Horizontal Mode (800x480 Landscape) - Zero Dependencies
Provides touch hitbox resolution, shift/symbol state management,
and generates standard HID Keyboard reports.
"""
import time
from hid.descriptor import (
    HID_KEY_NONE, HID_KEY_A, HID_KEY_B, HID_KEY_C, HID_KEY_D, HID_KEY_E,
    HID_KEY_F, HID_KEY_G, HID_KEY_H, HID_KEY_I, HID_KEY_J, HID_KEY_K,
    HID_KEY_L, HID_KEY_M, HID_KEY_N, HID_KEY_O, HID_KEY_P, HID_KEY_Q,
    HID_KEY_R, HID_KEY_S, HID_KEY_T, HID_KEY_U, HID_KEY_V, HID_KEY_W,
    HID_KEY_X, HID_KEY_Y, HID_KEY_Z, HID_KEY_1, HID_KEY_2, HID_KEY_3,
    HID_KEY_4, HID_KEY_5, HID_KEY_6, HID_KEY_7, HID_KEY_8, HID_KEY_9,
    HID_KEY_0, HID_KEY_ENTER, HID_KEY_ESC, HID_KEY_BACKSPACE, HID_KEY_TAB,
    HID_KEY_SPACE, HID_KEY_COMMA, HID_KEY_DOT, HID_KEY_SLASH,
    MOD_LEFT_CTRL, MOD_LEFT_SHIFT, MOD_LEFT_ALT, MOD_LEFT_GUI
)

EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
EV_ABS = 0x03

ABS_X              = 0x00
ABS_Y              = 0x01
ABS_MT_POSITION_X  = 0x35
ABS_MT_POSITION_Y  = 0x36
ABS_MT_TRACKING_ID = 0x39
BTN_TOUCH          = 0x14a

class KeyDefinition:
    def __init__(self, rect, label, shifted_label, keycode, is_modifier=False, mod_mask=0, action=None):
        self.rect = rect
        self.label = label
        self.shifted_label = shifted_label
        self.keycode = keycode
        self.is_modifier = is_modifier
        self.mod_mask = mod_mask
        self.action = action

    def contains(self, px, py):
        x, y, w, h = self.rect
        return x <= px <= (x + w) and y <= py <= (y + h)

class KeyboardEngine:
    def __init__(self, config: dict, on_keyboard_event, on_mode_toggle):
        self.config = config
        self.on_keyboard = on_keyboard_event
        self.on_mode_toggle = on_mode_toggle

        self.shift_active = False
        self.symbols_active = False
        self.ctrl_active = False
        self.alt_active = False
        self.gui_active = False

        self.raw_x = None
        self.raw_y = None
        self.pressed_key = None
        self.is_touching = False

        self.keys = []
        self._build_key_layout()

    def _build_key_layout(self):
        self.keys.clear()
        row1 = [
            ("Q", "1", HID_KEY_Q), ("W", "2", HID_KEY_W), ("E", "3", HID_KEY_E),
            ("R", "4", HID_KEY_R), ("T", "5", HID_KEY_T), ("Y", "6", HID_KEY_Y),
            ("U", "7", HID_KEY_U), ("I", "8", HID_KEY_I), ("O", "9", HID_KEY_O),
            ("P", "0", HID_KEY_P), ("⌫", "⌫", HID_KEY_BACKSPACE, 110)
        ]
        x = 10; y = 55; w_std = 60; h = 80
        for item in row1:
            w = item[3] if len(item) > 3 else w_std
            self.keys.append(KeyDefinition((x, y, w, h), item[0], item[1], item[2]))
            x += w + 8

        row2 = [
            ("A", "!", HID_KEY_A), ("S", "@", HID_KEY_S), ("D", "#", HID_KEY_D),
            ("F", "$", HID_KEY_F), ("G", "%", HID_KEY_G), ("H", "^", HID_KEY_H),
            ("J", "&", HID_KEY_J), ("K", "*", HID_KEY_K), ("L", "(", HID_KEY_L),
            ("ENTER ↵", "ENTER ↵", HID_KEY_ENTER, 140)
        ]
        x = 25; y = 145
        for item in row2:
            w = item[3] if len(item) > 3 else w_std
            self.keys.append(KeyDefinition((x, y, w, h), item[0], item[1], item[2]))
            x += w + 8

        self.keys.append(KeyDefinition((10, 235, 90, h), "⇧ SHIFT", "⇧ SHIFT", HID_KEY_NONE, action="toggle_shift"))
        row3 = [
            ("Z", ")", HID_KEY_Z), ("X", "-", HID_KEY_X), ("C", "+", HID_KEY_C),
            ("V", "=", HID_KEY_V), ("B", "[", HID_KEY_B), ("N", "]", HID_KEY_N),
            ("M", ";", HID_KEY_M), (",", ":", HID_KEY_COMMA), (".", "\"", HID_KEY_DOT),
            ("?", "/", HID_KEY_SLASH)
        ]
        x = 108; y = 235
        for item in row3:
            self.keys.append(KeyDefinition((x, y, w_std, h), item[0], item[1], item[2]))
            x += w_std + 8

        y = 325
        self.keys.append(KeyDefinition((10, y, 70, h), "123", "ABC", HID_KEY_NONE, action="toggle_sym"))
        self.keys.append(KeyDefinition((88, y, 65, h), "Ctrl", "Ctrl", HID_KEY_NONE, action="toggle_ctrl"))
        self.keys.append(KeyDefinition((161, y, 65, h), "Alt", "Alt", HID_KEY_NONE, action="toggle_alt"))
        self.keys.append(KeyDefinition((234, y, 320, h), "SPACE", "SPACE", HID_KEY_SPACE))
        self.keys.append(KeyDefinition((562, y, 65, h), "Win", "Win", HID_KEY_NONE, action="toggle_gui"))
        self.keys.append(KeyDefinition((635, y, 75, h), "Tab", "Tab", HID_KEY_TAB))
        self.keys.append(KeyDefinition((718, y, 70, h), "Esc", "Esc", HID_KEY_ESC))

        self.keys.append(KeyDefinition((580, 5, 210, 40), "⇄ SWITCH TO TOUCHPAD", "⇄ SWITCH TO TOUCHPAD", HID_KEY_NONE, action="toggle_mode"))

    def handle_touch_event(self, event):
        if event.type == EV_ABS:
            if event.code in (ABS_X, ABS_MT_POSITION_X):
                self.raw_x = event.value
            elif event.code in (ABS_Y, ABS_MT_POSITION_Y):
                self.raw_y = event.value
            elif event.code == ABS_MT_TRACKING_ID:
                if event.value >= 0:
                    self._on_touch_down()
                else:
                    self._on_touch_up()

        elif event.type == EV_KEY:
            if event.code == BTN_TOUCH:
                if event.value == 1:
                    self._on_touch_down()
                elif event.value == 0:
                    self._on_touch_up()

    def _on_touch_down(self):
        if self.raw_x is None or self.raw_y is None:
            return
        self.is_touching = True
        key = self._find_key_at(self.raw_x, self.raw_y)
        if not key:
            return

        self.pressed_key = key
        if key.action == "toggle_shift":
            self.shift_active = not self.shift_active
        elif key.action == "toggle_sym":
            self.symbols_active = not self.symbols_active
        elif key.action == "toggle_ctrl":
            self.ctrl_active = not self.ctrl_active
        elif key.action == "toggle_alt":
            self.alt_active = not self.alt_active
        elif key.action == "toggle_gui":
            self.gui_active = not self.gui_active
        elif key.action == "toggle_mode":
            self.on_mode_toggle()
        elif key.keycode != HID_KEY_NONE:
            mod = self._get_active_modifiers()
            self.on_keyboard(mod, [key.keycode])

    def _on_touch_up(self):
        if self.pressed_key and self.pressed_key.keycode != HID_KEY_NONE:
            self.on_keyboard(self._get_active_modifiers(), [])
        self.pressed_key = None
        self.is_touching = False

    def _get_active_modifiers(self):
        mod = 0
        if self.shift_active: mod |= MOD_LEFT_SHIFT
        if self.ctrl_active:  mod |= MOD_LEFT_CTRL
        if self.alt_active:   mod |= MOD_LEFT_ALT
        if self.gui_active:   mod |= MOD_LEFT_GUI
        return mod

    def _find_key_at(self, px, py):
        for key in self.keys:
            if key.contains(px, py):
                return key
        return None
