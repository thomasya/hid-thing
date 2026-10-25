"""
HID Report Descriptor and Packet Serialization for Car Thing Bluetooth HID
Supports:
- Report ID 0x01: Keyboard (Modifiers, Reserved, 6 Keycodes)
- Report ID 0x02: Mouse (3 Buttons, Delta X, Delta Y, Wheel)
- Report ID 0x03: Consumer Control (Media Play/Pause, Volume, etc.)
"""
import struct

# HID Protocol Constants
HID_DATA_INPUT_PREFIX = 0xA1

REPORT_ID_KEYBOARD = 0x01
REPORT_ID_MOUSE    = 0x02
REPORT_ID_CONSUMER = 0x03

# Standard USB HID Scancodes
HID_KEY_NONE       = 0x00
HID_KEY_A          = 0x04
HID_KEY_B          = 0x05
HID_KEY_C          = 0x06
HID_KEY_D          = 0x07
HID_KEY_E          = 0x08
HID_KEY_F          = 0x09
HID_KEY_G          = 0x0A
HID_KEY_H          = 0x0B
HID_KEY_I          = 0x0C
HID_KEY_J          = 0x0D
HID_KEY_K          = 0x0E
HID_KEY_L          = 0x0F
HID_KEY_M          = 0x10
HID_KEY_N          = 0x11
HID_KEY_O          = 0x12
HID_KEY_P          = 0x13
HID_KEY_Q          = 0x14
HID_KEY_R          = 0x15
HID_KEY_S          = 0x16
HID_KEY_T          = 0x17
HID_KEY_U          = 0x18
HID_KEY_V          = 0x19
HID_KEY_W          = 0x1A
HID_KEY_X          = 0x1B
HID_KEY_Y          = 0x1C
HID_KEY_Z          = 0x1D
HID_KEY_1          = 0x1E
HID_KEY_2          = 0x1F
HID_KEY_3          = 0x20
HID_KEY_4          = 0x21
HID_KEY_5          = 0x22
HID_KEY_6          = 0x23
HID_KEY_7          = 0x24
HID_KEY_8          = 0x25
HID_KEY_9          = 0x26
HID_KEY_0          = 0x27
HID_KEY_ENTER      = 0x28
HID_KEY_ESC        = 0x29
HID_KEY_BACKSPACE  = 0x2A
HID_KEY_TAB        = 0x2B
HID_KEY_SPACE      = 0x2C
HID_KEY_MINUS      = 0x2D
HID_KEY_EQUAL      = 0x2E
HID_KEY_LEFTBRACE  = 0x2F
HID_KEY_RIGHTBRACE = 0x30
HID_KEY_BACKSLASH  = 0x31
HID_KEY_SEMICOLON  = 0x33
HID_KEY_APOSTROPHE = 0x34
HID_KEY_GRAVE      = 0x35
HID_KEY_COMMA      = 0x36
HID_KEY_DOT        = 0x37
HID_KEY_SLASH      = 0x38
HID_KEY_CAPSLOCK   = 0x39
HID_KEY_F1         = 0x3A
HID_KEY_F2         = 0x3B
HID_KEY_F3         = 0x3C
HID_KEY_F4         = 0x3D
HID_KEY_RIGHT      = 0x4F
HID_KEY_LEFT       = 0x50
HID_KEY_DOWN       = 0x51
HID_KEY_UP         = 0x52

# Modifier bitmasks
MOD_LEFT_CTRL   = 1 << 0
MOD_LEFT_SHIFT  = 1 << 1
MOD_LEFT_ALT    = 1 << 2
MOD_LEFT_GUI    = 1 << 3
MOD_RIGHT_CTRL  = 1 << 4
MOD_RIGHT_SHIFT = 1 << 5
MOD_RIGHT_ALT   = 1 << 6
MOD_RIGHT_GUI   = 1 << 7

# Mouse button masks
MOUSE_BTN_LEFT   = 1 << 0
MOUSE_BTN_RIGHT  = 1 << 1
MOUSE_BTN_MIDDLE = 1 << 2

# Consumer Control Codes
CONSUMER_PLAY_PAUSE = 0x00CD
CONSUMER_NEXT_TRACK = 0x00B5
CONSUMER_PREV_TRACK = 0x00B6
CONSUMER_MUTE       = 0x00E2
CONSUMER_VOL_UP     = 0x00E9
CONSUMER_VOL_DOWN   = 0x00EA

def build_mouse_report(buttons: int, dx: int, dy: int, wheel: int) -> bytes:
    """
    Builds a 6-byte Bluetooth HID mouse packet.
    Format: [0xA1, 0x02, buttons_mask, dx, dy, wheel]
    """
    # Clamp to signed 8-bit integers (-127 to 127)
    c_dx = max(-127, min(127, int(dx)))
    c_dy = max(-127, min(127, int(dy)))
    c_wheel = max(-127, min(127, int(wheel)))
    return struct.pack("!BBBbbb", HID_DATA_INPUT_PREFIX, REPORT_ID_MOUSE, buttons & 0x07, c_dx, c_dy, c_wheel)

def build_keyboard_report(modifiers: int, keycodes: list) -> bytes:
    """
    Builds a 10-byte Bluetooth HID keyboard packet.
    Format: [0xA1, 0x01, modifiers, reserved, key1, key2, key3, key4, key5, key6]
    """
    keys = list(keycodes)[:6]
    while len(keys) < 6:
        keys.append(HID_KEY_NONE)
    return struct.pack("!BBBB6B", HID_DATA_INPUT_PREFIX, REPORT_ID_KEYBOARD, modifiers & 0xFF, 0x00, *keys)

def build_consumer_report(consumer_code: int) -> bytes:
    """
    Builds a 4-byte Bluetooth HID consumer control report.
    Format: [0xA1, 0x03, code_lsb, code_msb]
    """
    return struct.pack("!BBH", HID_DATA_INPUT_PREFIX, REPORT_ID_CONSUMER, consumer_code & 0xFFFF)
