#!/usr/bin/env python3
"""
Spotify Car Thing - Verified Bluetooth HID Master Controller (High-Speed)
Hardware: Amlogic S905D2, BlueZ 5.49, Linux 4.9.113 (aarch64)

Ground Truth Applied:
  • Touchscreen: /dev/input/event3 (tlsc6x_dbg) - Single-finger & Multi-touch, 200Hz smooth tracking
  • Rotary Dial: /dev/input/event1 (rotary@0) - Handles REL_HWHEEL (code 6) & REL_DIAL
  • Hardware Keys: /dev/input/event0 (gpio-keys) - Presets 1-4, Back, Dial Click
  • BlueZ daemon: /usr/libexec/bluetooth/bluetoothd
  • Connection: bluetoothctl auto-connect trigger to activate Windows L2CAP channels
"""

import os
import sys
import time
import select
import struct
import socket
import threading
import subprocess
import ctypes

# Confirmed Hardware Device Nodes
DEV_TOUCH   = "/dev/input/event3"
DEV_DIAL    = "/dev/input/event1"
DEV_BUTTONS = "/dev/input/event0"
BLUETOOTHD_BIN = "/usr/libexec/bluetooth/bluetoothd"

# Bluetooth Constants
L2CAP_PSM_CONTROL   = 0x0011  # PSM 17
L2CAP_PSM_INTERRUPT = 0x0013  # PSM 19
SOL_BLUETOOTH       = 274
BT_SECURITY         = 4
BT_SECURITY_MEDIUM  = 2

HID_PREFIX_DATA_INPUT = 0xA1
REPORT_ID_KEYBOARD    = 0x01
REPORT_ID_MOUSE       = 0x02
REPORT_ID_CONSUMER    = 0x03

# Linux Evdev Constants
EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
EV_ABS = 0x03

ABS_X              = 0x00
ABS_Y              = 0x01
ABS_MT_POSITION_X  = 0x35  # 53
ABS_MT_POSITION_Y  = 0x36  # 54
ABS_MT_TRACKING_ID = 0x39  # 57

BTN_TOUCH = 0x14A  # 330
BTN_0     = 0x100  # 256
KEY_ENTER = 28
KEY_BACK  = 158
KEY_BACKSPACE = 14
KEY_1     = 2
KEY_2     = 3
KEY_3     = 4
KEY_4     = 5

REL_X      = 0x00
REL_Y      = 0x01
REL_HWHEEL = 0x06  # Confirmed bit 0x40 on rotary@0
REL_DIAL   = 0x07
REL_WHEEL  = 0x08

CONSUMER_VOL_UP   = 0x00E9
CONSUMER_VOL_DOWN = 0x00EA

# USB HID Keyboard Modifiers & Usage IDs
MOD_LEFT_CTRL  = 0x01
MOD_LEFT_SHIFT = 0x02
MOD_LEFT_ALT   = 0x04
MOD_LEFT_GUI   = 0x08

HID_KEY_A, HID_KEY_B, HID_KEY_C, HID_KEY_D, HID_KEY_E = 0x04, 0x05, 0x06, 0x07, 0x08
HID_KEY_F, HID_KEY_G, HID_KEY_H, HID_KEY_I, HID_KEY_J = 0x09, 0x0A, 0x0B, 0x0C, 0x0D
HID_KEY_K, HID_KEY_L, HID_KEY_M, HID_KEY_N, HID_KEY_O = 0x0E, 0x0F, 0x10, 0x11, 0x12
HID_KEY_P, HID_KEY_Q, HID_KEY_R, HID_KEY_S, HID_KEY_T = 0x13, 0x14, 0x15, 0x16, 0x17
HID_KEY_U, HID_KEY_V, HID_KEY_W, HID_KEY_X, HID_KEY_Y = 0x18, 0x19, 0x1A, 0x1B, 0x1C
HID_KEY_Z = 0x1D

HID_KEY_1, HID_KEY_2, HID_KEY_3, HID_KEY_4, HID_KEY_5 = 0x1E, 0x1F, 0x20, 0x21, 0x22
HID_KEY_6, HID_KEY_7, HID_KEY_8, HID_KEY_9, HID_KEY_0 = 0x23, 0x24, 0x25, 0x26, 0x27

HID_KEY_ENTER      = 0x28
HID_KEY_ESC        = 0x29
HID_KEY_BACKSPACE  = 0x2A
HID_KEY_TAB        = 0x2B
HID_KEY_SPACE      = 0x2C
HID_KEY_MINUS      = 0x2D
HID_KEY_EQUAL      = 0x2E
HID_KEY_LEFTBRACE  = 0x2F
HID_KEY_RIGHTBRACE = 0x30
HID_KEY_SEMICOLON  = 0x33
HID_KEY_APOSTROPHE = 0x34
HID_KEY_COMMA      = 0x36
HID_KEY_DOT        = 0x37
HID_KEY_SLASH      = 0x38
HID_KEY_RIGHT      = 0x4F
HID_KEY_LEFT       = 0x50


class CarThingHID:
    def __init__(self, adapter="hci0"):
        self.adapter = adapter
        self.running = True
        self.bluez_proc = None
        self.bt_log = None
        self.agent_proc = None
        self.agent_master_fd = None
        self.sdp_sock = None
        self.libbt = None
        self.sdp_session = None
        self.sdp_rec = None

        # Sockets
        self.s_ctrl = None
        self.s_intr = None
        self.c_ctrl = None
        self.c_intr = None
        self.is_connected = False
        self.paired_host_mac = None
        self.trusted_hosts = set()

        # Orientation & Precision
        self.mode = "vertical_dial_top"  # 90° CCW vertical trackpad (dial on top)
        self.sens_x = 1.3
        self.sens_y = 1.3
        self.deadzone_px = 1             # Reduced deadzone for instant response

        # Touch Tracking & Keyboard State
        self.touch_active = False
        self.last_x = None
        self.last_y = None
        self.last_touch_time = 0
        self.touch_start_time = 0
        self.has_moved = False
        self.held_mouse_buttons = 0

        self.kbd_shift = False
        self.kbd_symbols = False
        self.kbd_ctrl = False
        self.kbd_alt = False
        self.kbd_gui = False
        self.kbd_pressed_idx = None
        self.kbd_keys = self._build_kbd_layout()

        # Input Node FDs
        self.fd_touch = None
        self.fd_dial = None
        self.fd_buttons = None
        self.fd_map = {}
        self.ui = None

        print("=" * 68, flush=True)
        print("    SPOTIFY CAR THING BLUETOOTH HID CONTROLLER (V4)", flush=True)
        print("=" * 68, flush=True)

    def _build_kbd_layout(self):
        keys = []
        w_std, h = 60, 80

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
            ("DEL", "DEL", HID_KEY_BACKSPACE, HID_KEY_BACKSPACE, 0, 110),
        ]
        x, y = 10, 55
        for item in row1:
            w = item[5] if len(item) > 5 else w_std
            keys.append({"rect": (x, y, w, h), "label": item[0], "sym": item[1], "key": item[2], "sym_key": item[3], "sym_mod": item[4]})
            x += w + 8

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
            ("ENTER", "ENTER", HID_KEY_ENTER, HID_KEY_ENTER, 0, 140),
        ]
        x, y = 25, 145
        for item in row2:
            w = item[5] if len(item) > 5 else w_std
            keys.append({"rect": (x, y, w, h), "label": item[0], "sym": item[1], "key": item[2], "sym_key": item[3], "sym_mod": item[4]})
            x += w + 8

        y = 235
        keys.append({"rect": (10, y, 90, h), "label": "SHIFT", "sym": "SHIFT", "action": "toggle_shift"})
        row3 = [
            ("Z", ")", HID_KEY_Z, HID_KEY_0, MOD_LEFT_SHIFT),
            ("X", "-", HID_KEY_X, HID_KEY_MINUS, 0),
            ("C", "+", HID_KEY_C, HID_KEY_EQUAL, MOD_LEFT_SHIFT),
            ("V", "=", HID_KEY_V, HID_KEY_EQUAL, 0),
            ("B", "[", HID_KEY_B, HID_KEY_LEFTBRACE, 0),
            ("N", "]", HID_KEY_N, HID_KEY_RIGHTBRACE, 0),
            ("M", ";", HID_KEY_M, HID_KEY_SEMICOLON, 0),
            (",", ":", HID_KEY_COMMA, HID_KEY_SEMICOLON, MOD_LEFT_SHIFT),
            (".", "\"", HID_KEY_DOT, HID_KEY_APOSTROPHE, MOD_LEFT_SHIFT),
            ("?", "/", HID_KEY_SLASH, HID_KEY_SLASH, 0),
        ]
        x = 108
        for item in row3:
            keys.append({"rect": (x, y, w_std, h), "label": item[0], "sym": item[1], "key": item[2], "sym_key": item[3], "sym_mod": item[4]})
            x += w_std + 8

        y = 325
        keys.append({"rect": (10, y, 70, h), "label": "123", "sym": "ABC", "action": "toggle_sym"})
        keys.append({"rect": (88, y, 65, h), "label": "CTRL", "sym": "CTRL", "action": "toggle_ctrl"})
        keys.append({"rect": (161, y, 65, h), "label": "ALT", "sym": "ALT", "action": "toggle_alt"})
        keys.append({"rect": (234, y, 320, h), "label": "SPACE", "sym": "SPACE", "key": HID_KEY_SPACE, "sym_key": HID_KEY_SPACE, "sym_mod": 0})
        keys.append({"rect": (562, y, 65, h), "label": "WIN", "sym": "WIN", "action": "toggle_gui"})
        keys.append({"rect": (635, y, 75, h), "label": "TAB", "sym": "TAB", "key": HID_KEY_TAB, "sym_key": HID_KEY_TAB, "sym_mod": 0})
        keys.append({"rect": (718, y, 70, h), "label": "ESC", "sym": "ESC", "key": HID_KEY_ESC, "sym_key": HID_KEY_ESC, "sym_mod": 0})

        keys.append({"rect": (580, 14, 210, 30), "label": "TOUCHPAD", "sym": "TOUCHPAD", "action": "toggle_mode"})
        return keys

    def _sync_kbd_ui(self, action=None):
        self._ui_update(
            action=action,
            kbd_state={
                "shift": self.kbd_shift,
                "symbols": self.kbd_symbols,
                "ctrl": self.kbd_ctrl,
                "alt": self.kbd_alt,
                "gui": self.kbd_gui,
                "pressed": self.kbd_pressed_idx,
            },
        )

    def _ui_update(self, **kwargs):
        if self.ui:
            self.ui.update_state(**kwargs)

    def start_ui(self):
        try:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            from hid_ui import WaylandUI
            # Wait briefly for Weston Wayland socket during early boot
            for _ in range(20):
                if os.path.exists("/run/wayland/wayland-0"):
                    break
                time.sleep(0.4)
            self.ui = WaylandUI()
            if not self.ui.start():
                self.ui = None
            else:
                self.ui.update_state(kbd_keys=self.kbd_keys)
        except Exception as e:
            print(f"      [!] UI load notice: {e}", flush=True)
            self.ui = None

    def stop_stock_services(self):
        standalone = os.environ.get("CARTHING_STANDALONE") == "1" or ("--standalone" in sys.argv)
        if standalone:
            print("[1/5] Standalone boot mode — starting HID UI...", flush=True)
            self.start_ui()
            return

        print("[1/5] Stopping stock Spotify app & starting HID UI...", flush=True)
        try:
            subprocess.run(["supervisorctl", "stop", "superbird"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
            subprocess.run(["supervisorctl", "stop", "all"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        except Exception:
            pass

        for p in ["qt-superbird-app", "superbird", "supervisord", "webapp"]:
            try:
                subprocess.run(["killall", "-9", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass

        self.start_ui()

    def restart_bluez_daemon(self):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(script_dir, "bluetoothd_patched"),
            "/var/lib/carthing-hid/bluetoothd_patched",
            "/tmp/bluetoothd_patched",
            "/root/bluetoothd_patched",
            BLUETOOTHD_BIN,
        ]
        bt_bin = next((p for p in candidates if os.path.exists(p)), BLUETOOTHD_BIN)
        bt_conf = "/tmp/bt_hid_main.conf"
        print(f"[2/5] Starting BlueZ daemon ({bt_bin})...", flush=True)
        subprocess.run(["killall", "-9", "bluetoothd", "bluetoothd_patched", "bluetoothctl"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["rm", "-f", "/var/run/sdp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Write isolated HID BlueZ config in /tmp so stock /etc/bluetooth/main.conf stays untouched
        try:
            with open(bt_conf, "w") as f:
                f.write(
                    "[General]\n"
                    "Name = Car Thing\n"
                    "Class = 0x0025c0\n"
                    "DiscoverableTimeout = 0\n"
                    "PairableTimeout = 0\n"
                    "ControllerMode = bredr\n"
                )
        except Exception as e:
            print(f"      [!] Config write notice: {e}", flush=True)

        # Ensure Discoverable=true statically in BlueZ adapter settings
        try:
            import glob
            adapter_mac = self._get_adapter_mac()
            settings_files = glob.glob("/var/lib/bluetooth/*/settings")
            for sf in settings_files:
                try:
                    with open(sf, "w") as f:
                        f.write("[General]\nDiscoverable=true\nAlias=Car Thing HID\n")
                except Exception:
                    pass
            if not settings_files and adapter_mac:
                adapter_dir = f"/var/lib/bluetooth/{adapter_mac}"
                os.makedirs(adapter_dir, exist_ok=True)
                with open(f"{adapter_dir}/settings", "w") as f:
                    f.write("[General]\nDiscoverable=true\nAlias=Car Thing HID\n")
        except Exception as e:
            print(f"      [!] Settings update: {e}", flush=True)

        # Ensure Secure Connections (SC) is enabled before bluetoothd starts
        # so Type=7 P-256 link keys persist and auto-reconnect cleanly after cold reboots
        subprocess.run(["btmgmt", "power", "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["btmgmt", "sc", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["btmgmt", "power", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        time.sleep(0.5)

        try:
            self.bluez_proc = subprocess.Popen([
                bt_bin, "-f", bt_conf, "-C", "-E", "-P", "input,dev_strategy", "-n"
            ])
            time.sleep(1.2)
            print("      • BlueZ daemon running in user-space HID mode.", flush=True)
        except Exception as e:
            print(f"      [!] BlueZ start notice: {e}", flush=True)

    def setup_bluetooth(self):
        print("[3/5] Configuring radio, SDP HID profile & pairing agent...", flush=True)

        def _u8(v): return b"\x08" + struct.pack("!B", v)
        def _u16(v): return b"\x09" + struct.pack("!H", v)
        def _bool(v): return b"\x28" + struct.pack("!B", 1 if v else 0)
        def _uuid16(v): return b"\x19" + struct.pack("!H", v)
        def _text(v):
            if isinstance(v, str): v = v.encode("utf-8")
            if len(v) < 256: return b"\x25" + struct.pack("!B", len(v)) + v
            else: return b"\x26" + struct.pack("!H", len(v)) + v
        def _seq(items):
            c = b"".join(items)
            if len(c) < 256: return b"\x35" + struct.pack("!B", len(c)) + c
            else: return b"\x36" + struct.pack("!H", len(c)) + c

        # Validated Combo HID Descriptor (Keyboard + Mouse + Consumer)
        # 1. Keyboard (Report ID 1) with LED output report
        # 2. Mouse (Report ID 2): Buttons 1-3, X, Y, Wheel
        # 3. Consumer (Report ID 3): Volume Up/Down, Media Controls (Usage Max matches Logical Max)
        report_desc = bytes.fromhex(
            "05010906a1018501050719e029e71500250175019508810295017508810195057501050819012905910295017503910195067508150025650507190029658100c0"
            "05010902a10185020901a1000509190129031500250175019503810275059501810105010930093109381581257f750895038106c0c0"
            "050c0901a1018503150026ff0319002aff03751095018100c0"
        )

        record = _seq([
            _u16(0x0001), _seq([_uuid16(0x1124)]),
            _u16(0x0004), _seq([_seq([_uuid16(0x0100), _u16(17)]), _seq([_uuid16(0x0011)])]),
            _u16(0x0005), _seq([_uuid16(0x1002)]),  # BrowseGroupList: PublicBrowseRoot
            _u16(0x0006), _seq([_u16(0x656e), _u16(0x006a), _u16(0x0100)]),
            _u16(0x0009), _seq([_seq([_uuid16(0x1124), _u16(0x0100)])]),
            _u16(0x000d), _seq([_seq([_seq([_uuid16(0x0100), _u16(19)]), _seq([_uuid16(0x0011)])])]),
            _u16(0x0100), _text("Car Thing"),
            _u16(0x0101), _text("Car Thing Trackpad & Dial"),
            _u16(0x0102), _text("Spotify"),
            _u16(0x0200), _u16(0x0100),             # HIDDeviceReleaseNumber (UINT16)
            _u16(0x0201), _u16(0x0111),             # HIDParserVersion (UINT16)
            _u16(0x0202), _u8(0xc0),                # HIDDeviceSubclass (UINT8: Combo Keyboard/Mouse)
            _u16(0x0203), _u8(0x00),                # HIDCountryCode (UINT8)
            _u16(0x0204), _bool(True),              # HIDVirtualCable (BOOLEAN)
            _u16(0x0205), _bool(True),              # HIDReconnectInitiate (BOOLEAN)
            _u16(0x0206), _seq([_seq([_u8(0x22), _text(report_desc)])]),
            _u16(0x0207), _seq([_seq([_u16(0x0409), _u16(0x0100)])]),
            _u16(0x0208), _bool(False),             # HIDSDPDisable (BOOLEAN)
            _u16(0x0209), _bool(False),             # HIDBatteryPower (BOOLEAN)
            _u16(0x020a), _bool(True),              # HIDRemoteWake (BOOLEAN)
            _u16(0x020b), _u16(0x0100),             # HIDProfileVersion (UINT16)
            _u16(0x020c), _u16(0x1f40),             # HIDSupervisionTimeout (UINT16)
            _u16(0x020d), _bool(True),              # HIDNormallyConnectable (BOOLEAN)
            _u16(0x020e), _bool(True),              # HIDBootDevice (BOOLEAN)
        ])

        # Register SDP record via libbluetooth.so
        sdp_registered = False
        try:
            self.libbt = ctypes.CDLL("/usr/lib/libbluetooth.so", use_errno=True)

            class bdaddr_t(ctypes.Structure):
                _fields_ = [("b", ctypes.c_uint8 * 6)]

            BDADDR_ANY   = bdaddr_t((ctypes.c_uint8 * 6)(0, 0, 0, 0, 0, 0))
            BDADDR_LOCAL = bdaddr_t((ctypes.c_uint8 * 6)(0, 0, 0, 0xff, 0xff, 0xff))

            self.libbt.sdp_connect.argtypes = [ctypes.POINTER(bdaddr_t), ctypes.POINTER(bdaddr_t), ctypes.c_uint32]
            self.libbt.sdp_connect.restype = ctypes.c_void_p

            self.libbt.sdp_close.argtypes = [ctypes.c_void_p]
            self.libbt.sdp_close.restype = ctypes.c_int

            self.libbt.sdp_extract_pdu.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
            self.libbt.sdp_extract_pdu.restype = ctypes.c_void_p

            self.libbt.sdp_record_register.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint8]
            self.libbt.sdp_record_register.restype = ctypes.c_int

            for attempt in range(12):
                self.sdp_session = self.libbt.sdp_connect(ctypes.byref(BDADDR_ANY), ctypes.byref(BDADDR_LOCAL), 0)
                if self.sdp_session:
                    break
                time.sleep(0.5)

            # Purge stock AVRCP records so Windows associates solely with HID
            for h in ["0x10001", "0x10002"]:
                subprocess.run(["sdptool", "del", h], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            if self.sdp_session:
                scanned = ctypes.c_int(0)
                self.sdp_rec = self.libbt.sdp_extract_pdu(record, len(record), ctypes.byref(scanned))
                ret = self.libbt.sdp_record_register(self.sdp_session, self.sdp_rec, 0)
                if ret == 0:
                    print("      • Full HID SDP Record registered via libbluetooth.", flush=True)
                    sdp_registered = True
                else:
                    print(f"      [!] sdp_record_register error: {ret}", flush=True)
            else:
                print("      [!] Failed to connect to local SDP session.", flush=True)
        except Exception as e:
            print(f"      [!] libbluetooth registration notice: {e}", flush=True)

        if not sdp_registered:
            raise RuntimeError("Fatal: Could not register full HID SDP record with BlueZ!")

        subprocess.run(["hciconfig", "hci0", "piscan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("      • Radio set to connectable & discoverable (PSCAN ISCAN).", flush=True)

        # Register NoInputNoOutput ("Just Works") default pairing agent via bluetoothctl PTY
        self._start_pairing_agent()

    def _start_pairing_agent(self):
        try:
            import pty
            master, slave = pty.openpty()
            self.agent_master = master
            self.agent_proc = subprocess.Popen(
                ["bluetoothctl"],
                stdin=slave, stdout=slave, stderr=slave, close_fds=True
            )
            os.close(slave)
            time.sleep(0.5)
            os.write(master, b"agent off\nagent NoInputNoOutput\ndefault-agent\npairable on\n")

            def _agent_pump():
                buf = ""
                while self.running:
                    try:
                        r, _, _ = select.select([master], [], [], 0.5)
                        if r:
                            chunk = os.read(master, 4096)
                            if not chunk:
                                break
                            text = chunk.decode("utf-8", "ignore")
                            buf += text
                            if "(yes/no)" in buf or "Authorize service" in buf or "Confirm passkey" in buf:
                                os.write(master, b"yes\n")
                                print("[+] Pairing agent auto-accepted request.", flush=True)
                                buf = ""
                            if len(buf) > 4096:
                                buf = buf[-1024:]
                    except Exception:
                        break

            threading.Thread(target=_agent_pump, daemon=True).start()
            print("      • BlueZ NoInputNoOutput pairing agent registered.", flush=True)
        except Exception as e:
            print(f"      [!] Pairing agent notice: {e}", flush=True)

    def open_inputs(self):
        print("[4/5] Opening confirmed hardware input nodes...")
        self.fd_map.clear()

        # Touchscreen: event3 (tlsc6x_dbg)
        if os.path.exists(DEV_TOUCH):
            try:
                self.fd_touch = os.open(DEV_TOUCH, os.O_RDONLY | os.O_NONBLOCK)
                self.fd_map[self.fd_touch] = "touch"
                print(f"      • Attached Touchscreen -> {DEV_TOUCH} (tlsc6x_dbg)")
            except Exception as e:
                print(f"      [!] Failed to open touch {DEV_TOUCH}: {e}")

        # Rotary Dial: event1 (rotary@0)
        if os.path.exists(DEV_DIAL):
            try:
                self.fd_dial = os.open(DEV_DIAL, os.O_RDONLY | os.O_NONBLOCK)
                self.fd_map[self.fd_dial] = "dial"
                print(f"      • Attached Rotary Dial -> {DEV_DIAL} (rotary@0)")
            except Exception as e:
                print(f"      [!] Failed to open dial {DEV_DIAL}: {e}")

        # Hardware Keys: event0 (gpio-keys)
        if os.path.exists(DEV_BUTTONS):
            try:
                self.fd_buttons = os.open(DEV_BUTTONS, os.O_RDONLY | os.O_NONBLOCK)
                self.fd_map[self.fd_buttons] = "buttons"
                print(f"      • Attached Hardware Keys -> {DEV_BUTTONS} (gpio-keys)")
            except Exception as e:
                print(f"      [!] Failed to open buttons {DEV_BUTTONS}: {e}")

    def bind_l2cap_servers(self):
        print("[5/5] Binding L2CAP server sockets on PSM 17 & 19...")
        for attempt in range(5):
            try:
                if self.s_ctrl:
                    try: self.s_ctrl.close()
                    except Exception: pass
                if self.s_intr:
                    try: self.s_intr.close()
                    except Exception: pass

                self.s_ctrl = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
                self.s_ctrl.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try: self.s_ctrl.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack("BB", BT_SECURITY_MEDIUM, 0))
                except Exception: pass
                self.s_ctrl.bind(("00:00:00:00:00:00", L2CAP_PSM_CONTROL))
                self.s_ctrl.listen(1)

                self.s_intr = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
                self.s_intr.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try: self.s_intr.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack("BB", BT_SECURITY_MEDIUM, 0))
                except Exception: pass
                self.s_intr.bind(("00:00:00:00:00:00", L2CAP_PSM_INTERRUPT))
                self.s_intr.listen(1)
                break
            except OSError as e:
                if attempt < 4:
                    time.sleep(1.0)
                else:
                    raise e

        print("\n" + "=" * 68, flush=True)
        print("  [*] READY AND LISTENING FOR WINDOWS CONNECTION!", flush=True)
        print("  [*] In Windows: Device will automatically connect as Mouse/Trackpad.", flush=True)
        print("=" * 68 + "\n", flush=True)

    def _control_handler(self, sock):
        while self.running and sock:
            try:
                data = sock.recv(1024)
                if not data:
                    break
                header = data[0]
                msg_type = header & 0xF0
                if msg_type == 0x40:  # GET_REPORT
                    rep_id = data[1] if len(data) > 1 else REPORT_ID_MOUSE
                    if rep_id == REPORT_ID_MOUSE:
                        sock.send(bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, 0, 0, 0, 0]))
                    elif rep_id == REPORT_ID_KEYBOARD:
                        sock.send(bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0]))
                    elif rep_id == REPORT_ID_CONSUMER:
                        sock.send(bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, 0, 0]))
                    else:
                        sock.send(b"\x02")  # HANDSHAKE ERR_INVALID_REP_ID
                elif msg_type == 0x80:  # GET_PROTOCOL
                    sock.send(b"\xA0\x01")  # DATA: 1 (Report Protocol)
                else:
                    # HANDSHAKE SUCCESS (0x00) for SET_REPORT, SET_IDLE, SET_PROTOCOL, HID_CONTROL
                    try: sock.send(b"\x00")
                    except Exception: pass
            except Exception:
                break
        print("[!] Control channel closed.", flush=True)
        self.is_connected = False
        self._ui_update(connected=False)
        self.c_ctrl = None
        if self.c_intr:
            try: self.c_intr.close()
            except Exception: pass
            self.c_intr = None

    def check_inbound_connection(self):
        # Check control channel (PSM 17)
        if not self.c_ctrl and self.s_ctrl:
            try:
                r, _, _ = select.select([self.s_ctrl], [], [], 0.001)
                if r:
                    self.c_ctrl, ctrl_peer = self.s_ctrl.accept()
                    print(f"[+] Windows connected to Control Channel (PSM 17) from: {ctrl_peer[0]}", flush=True)
                    self.paired_host_mac = ctrl_peer[0]
                    t_ctrl = threading.Thread(target=self._control_handler, args=(self.c_ctrl,), daemon=True)
                    t_ctrl.start()
            except Exception as e:
                print(f"[-] Control accept error: {e}", flush=True)

        # Check interrupt channel (PSM 19)
        if not self.c_intr and self.s_intr:
            try:
                r, _, _ = select.select([self.s_intr], [], [], 0.001)
                if r:
                    self.c_intr, intr_peer = self.s_intr.accept()
                    print(f"[+] Windows connected to Interrupt Channel (PSM 19) from: {intr_peer[0]}", flush=True)
            except Exception as e:
                print(f"[-] Interrupt accept error: {e}", flush=True)

        if self.c_ctrl and self.c_intr and not self.is_connected:
            self.is_connected = True
            self._ui_update(connected=True, host_mac=self.paired_host_mac or "", action="CONNECTED")
            print("\n" + "=" * 68)
            print(f"  [SUCCESS] Bluetooth HID Connection ESTABLISHED to Windows ({self.paired_host_mac})!")
            print(f"            Active Orientation: {self.mode.upper()}")
            print("            Swipe screen to move cursor. Spin dial to scroll.")
            print("=" * 68 + "\n")
            return True

        return False

    def _get_adapter_mac(self):
        try:
            addr_path = f"/sys/class/bluetooth/{self.adapter}/address"
            if os.path.exists(addr_path):
                with open(addr_path, "r") as f:
                    mac = f.read().strip().upper()
                    if len(mac) == 17:
                        return mac
        except Exception:
            pass
        try:
            out = subprocess.check_output(["hciconfig", self.adapter], text=True, stderr=subprocess.DEVNULL)
            for token in out.split():
                if len(token) == 17 and token.count(":") == 5:
                    return token.upper()
        except Exception:
            pass
        return None

    def get_paired_windows_mac(self):
        try:
            import glob
            adapter_mac = self._get_adapter_mac()
            pattern = (
                f"/var/lib/bluetooth/{adapter_mac}/??:??:??:??:??:??/info"
                if adapter_mac else
                "/var/lib/bluetooth/??:??:??:??:??:??/??:??:??:??:??:??/info"
            )
            for info_path in glob.glob(pattern):
                try:
                    with open(info_path, "r") as f:
                        if "[LinkKey]" in f.read():
                            return os.path.basename(os.path.dirname(info_path))
                except Exception:
                    pass
        except Exception:
            pass
        return None

    def connect_outbound(self, target_mac):
        if self.is_connected or self.c_ctrl or self.c_intr:
            return
        try:
            c = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            c.settimeout(2.0)
            c.connect((target_mac, L2CAP_PSM_CONTROL))
            c.settimeout(None)
            self.c_ctrl = c
            self.paired_host_mac = target_mac
            t_ctrl = threading.Thread(target=self._control_handler, args=(self.c_ctrl,), daemon=True)
            t_ctrl.start()

            i = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            i.settimeout(2.0)
            i.connect((target_mac, L2CAP_PSM_INTERRUPT))
            i.settimeout(None)
            self.c_intr = i

            self.is_connected = True
            self._ui_update(connected=True, host_mac=target_mac, action="CONNECTED")
            print("\n" + "=" * 68, flush=True)
            print(f"  [SUCCESS] Bluetooth HID Outbound Connection ESTABLISHED to Windows ({target_mac})!", flush=True)
            print(f"            Active Orientation: {self.mode.upper()}", flush=True)
            print("            Swipe screen to move cursor. Spin dial to scroll.", flush=True)
            print("=" * 68 + "\n", flush=True)
        except Exception:
            if self.c_ctrl:
                try: self.c_ctrl.close()
                except Exception: pass
                self.c_ctrl = None
            if self.c_intr:
                try: self.c_intr.close()
                except Exception: pass
                self.c_intr = None

    def send_mouse(self, buttons=0, dx=0, dy=0, wheel=0):
        if not self.is_connected or not self.c_intr:
            return
        c_dx = max(-127, min(127, int(dx))) & 0xFF
        c_dy = max(-127, min(127, int(dy))) & 0xFF
        c_wh = max(-127, min(127, int(wheel))) & 0xFF
        packet = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, buttons & 0x07, c_dx, c_dy, c_wh])
        try:
            self.c_intr.send(packet)
        except Exception:
            self.is_connected = False

    def send_consumer(self, usage_id):
        if not self.is_connected or not self.c_intr:
            return
        packet = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, usage_id & 0xFF, (usage_id >> 8) & 0xFF])
        try:
            self.c_intr.send(packet)
            time.sleep(0.015)
            self.c_intr.send(bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, 0x00, 0x00]))
        except Exception:
            self.is_connected = False

    def send_keyboard(self, modifiers=0, keycode=0):
        if not self.is_connected or not self.c_intr:
            return
        down = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, modifiers & 0xFF, 0x00, keycode & 0xFF, 0, 0, 0, 0, 0])
        up   = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0])
        try:
            self.c_intr.send(down)
            time.sleep(0.015)
            self.c_intr.send(up)
        except Exception:
            self.is_connected = False

    def parse_events(self, data):
        events = []
        ev_fmt = "=llHHi"
        ev_size = struct.calcsize(ev_fmt)
        n = len(data) - (len(data) % ev_size)
        for off in range(0, n, ev_size):
            sec, usec, ev_type, code, val = struct.unpack_from(ev_fmt, data, off)
            events.append((ev_type, code, val))
        return events

    def handle_touch_down(self):
        self.touch_active = True
        self.touch_start_time = time.time()
        self.last_touch_time = self.touch_start_time
        self.has_moved = False

    def _hit_test_kbd(self, raw_x, raw_y):
        # Landscape 800x480: px = raw_y (0..799), py = 479 - raw_x (0..479)
        px = raw_y
        py = 479 - raw_x
        for idx, k in enumerate(self.kbd_keys):
            x, y, w, h = k["rect"]
            if x <= px <= x + w and y <= py <= y + h:
                return idx
        return None

    def _fire_kbd_key(self, idx):
        k = self.kbd_keys[idx]
        action = k.get("action")
        if action == "toggle_shift":
            self.kbd_shift = not self.kbd_shift
            self._sync_kbd_ui(action="SHIFT ON" if self.kbd_shift else "SHIFT OFF")
            return
        if action == "toggle_sym":
            self.kbd_symbols = not self.kbd_symbols
            self._sync_kbd_ui(action="SYMBOLS" if self.kbd_symbols else "LETTERS")
            return
        if action == "toggle_ctrl":
            self.kbd_ctrl = not self.kbd_ctrl
            self._sync_kbd_ui(action="CTRL ON" if self.kbd_ctrl else "CTRL OFF")
            return
        if action == "toggle_alt":
            self.kbd_alt = not self.kbd_alt
            self._sync_kbd_ui(action="ALT ON" if self.kbd_alt else "ALT OFF")
            return
        if action == "toggle_gui":
            self.kbd_gui = not self.kbd_gui
            self._sync_kbd_ui(action="WIN ON" if self.kbd_gui else "WIN OFF")
            return
        if action == "toggle_mode":
            self.toggle_mode()
            return

        mods = 0
        if self.kbd_ctrl:  mods |= MOD_LEFT_CTRL
        if self.kbd_shift: mods |= MOD_LEFT_SHIFT
        if self.kbd_alt:   mods |= MOD_LEFT_ALT
        if self.kbd_gui:   mods |= MOD_LEFT_GUI

        if self.kbd_symbols:
            keycode = k.get("sym_key", 0)
            mods |= k.get("sym_mod", 0)
            lbl = k.get("sym", k["label"])
        else:
            keycode = k.get("key", 0)
            if k["label"] == "?":
                mods |= MOD_LEFT_SHIFT
            lbl = k["label"]
            if len(lbl) == 1 and lbl.isalpha():
                lbl = lbl.upper() if self.kbd_shift else lbl.lower()

        if keycode:
            print(f"[*] [Key] {lbl} (mods=0x{mods:02x}, code=0x{keycode:02x})")
            self.send_keyboard(mods, keycode)

        # Auto-release sticky modifiers after key press
        self.kbd_shift = False
        self.kbd_ctrl = False
        self.kbd_alt = False
        self.kbd_gui = False
        self._sync_kbd_ui(action=f"Key: {lbl}")

    def handle_touch_motion(self, raw_x, raw_y):
        now = time.time()
        self.last_touch_time = now

        if self.mode == "horizontal":
            idx = self._hit_test_kbd(raw_x, raw_y)
            self._ui_update(touch_active=True, touch_pos=(raw_x, raw_y))
            if idx != self.kbd_pressed_idx:
                lbl = self.kbd_keys[idx]["label"] if idx is not None else "NONE"
                print(f"[*] [Kbd Touch] Raw=({raw_x}, {raw_y}) -> Kbd=({raw_y}, {479 - raw_x}) -> {lbl}", flush=True)
                self.kbd_pressed_idx = idx
                self._sync_kbd_ui()
            return

        if self.last_x is None or self.last_y is None:
            self.last_x = raw_x
            self.last_y = raw_y
            return

        dx_raw = raw_x - self.last_x
        dy_raw = raw_y - self.last_y

        # Vertical (Dial at Top, Buttons 1-4 on Left):
        # Native tlsc6x_dbg is portrait 480x800 (+X toward buttons 1-4, +Y toward dial)
        # Physical swipe Right = -dx_raw, Physical swipe Down = -dy_raw
        dx = -dx_raw * self.sens_x
        dy = -dy_raw * self.sens_y

        self._ui_update(touch_active=True, touch_pos=(raw_x, raw_y))

        dist_sq = dx_raw * dx_raw + dy_raw * dy_raw
        if dist_sq < (self.deadzone_px * self.deadzone_px):
            return

        self.has_moved = True
        status = "SENT TO WINDOWS" if self.is_connected else "READY (Bluetooth Waiting)"
        print(f"[*] [Touch Move] Raw=({raw_x}, {raw_y}) -> Cursor=(dx={int(dx):+3d}, dy={int(dy):+3d}) [{status}]")
        self.send_mouse(buttons=self.held_mouse_buttons, dx=dx, dy=dy, wheel=0)
        self.last_x = raw_x
        self.last_y = raw_y

    def handle_touch_up(self):
        if not self.touch_active:
            return
        if self.mode == "horizontal":
            idx = self.kbd_pressed_idx
            self.kbd_pressed_idx = None
            self.touch_active = False
            self.last_x = None
            self.last_y = None
            self._ui_update(touch_active=False)
            if idx is not None:
                self._fire_kbd_key(idx)
            else:
                self._sync_kbd_ui()
            return

        duration_ms = (time.time() - self.touch_start_time) * 1000.0
        if (not self.has_moved) and duration_ms < 300.0:
            print("[*] [Touch Tap] -> Mouse Left Click")
            self._ui_update(left_click=True)
            self.send_mouse(buttons=0x01, dx=0, dy=0, wheel=0)
            time.sleep(0.02)
            self.send_mouse(buttons=0x00, dx=0, dy=0, wheel=0)
        self.touch_active = False
        self.last_x = None
        self.last_y = None
        self._ui_update(touch_active=False)

    def toggle_mode(self):
        if self.mode == "vertical_dial_top":
            self.mode = "horizontal"
            print("\n[*] Mode switched -> HORIZONTAL KEYBOARD (Landscape 800x480)\n")
            self._ui_update(mode=self.mode, action="KEYBOARD")
        else:
            self.mode = "vertical_dial_top"
            self.kbd_pressed_idx = None
            print("\n[*] Mode switched -> VERTICAL TRACKPAD (Dial at Top, 480x800)\n")
            self._ui_update(mode=self.mode, action="TRACKPAD")

    def run(self):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
        self.stop_stock_services()
        self.restart_bluez_daemon()
        self.setup_bluetooth()
        self.open_inputs()
        self.bind_l2cap_servers()

        curr_raw_x = None
        curr_raw_y = None
        touch_dirty = False
        last_outbound_attempt = 0

        while self.running:
            if not self.is_connected:
                self.check_inbound_connection()
                now = time.time()
                if not self.is_connected and (now - last_outbound_attempt > 3.0):
                    last_outbound_attempt = now
                    target_mac = self.get_paired_windows_mac()
                    if target_mac:
                        self.connect_outbound(target_mac)


            # Poll inputs at 200Hz (0.005s) for smooth response
            try:
                r, _, _ = select.select(list(self.fd_map.keys()), [], [], 0.005)
                for fd in r:
                    dev_kind = self.fd_map.get(fd)
                    try:
                        chunk = os.read(fd, 24 * 32)
                    except (BlockingIOError, OSError):
                        continue
                    if not chunk:
                        continue

                    for ev_type, code, val in self.parse_events(chunk):
                        # Touchscreen (/dev/input/event3)
                        if dev_kind == "touch":
                            if ev_type == EV_ABS:
                                if code in (ABS_MT_POSITION_X, ABS_X):
                                    curr_raw_x = val
                                    touch_dirty = True
                                elif code in (ABS_MT_POSITION_Y, ABS_Y):
                                    curr_raw_y = val
                                    touch_dirty = True
                                elif code == ABS_MT_TRACKING_ID:
                                    if val >= 0:
                                        self.handle_touch_down()
                                    else:
                                        self.handle_touch_up()
                                        touch_dirty = False
                            elif ev_type == EV_KEY and code == BTN_TOUCH:
                                if val == 1: self.handle_touch_down()
                                else:
                                    self.handle_touch_up()
                                    touch_dirty = False
                            elif ev_type == EV_SYN:
                                if touch_dirty and curr_raw_x is not None and curr_raw_y is not None:
                                    if not self.touch_active:
                                        self.handle_touch_down()
                                    self.handle_touch_motion(curr_raw_x, curr_raw_y)
                                    touch_dirty = False

# Rotary Dial (/dev/input/event1 - REL_HWHEEL / REL_DIAL)
                        elif dev_kind == "dial":
                            if ev_type == EV_REL:
                                if self.mode == "horizontal":
                                    if val > 0:
                                        print("[*] [Dial Turn] -> RIGHT ARROW")
                                        self._ui_update(action="RIGHT")
                                        self.send_keyboard(0, HID_KEY_RIGHT)
                                    else:
                                        print("[*] [Dial Turn] -> LEFT ARROW")
                                        self._ui_update(action="LEFT")
                                        self.send_keyboard(0, HID_KEY_LEFT)
                                else:
                                    wheel_step = -1 if val > 0 else 1
                                    label = "SCROLL UP" if wheel_step > 0 else "SCROLL DOWN"
                                    print(f"[*] [Dial Turn] val={val} -> {label}")
                                    self._ui_update(action=label)
                                    self.send_mouse(buttons=self.held_mouse_buttons, dx=0, dy=0, wheel=wheel_step)

                        # Hardware Buttons (/dev/input/event0)
                        elif dev_kind == "buttons":
                            if ev_type == EV_KEY:
                                if code in (KEY_ENTER, BTN_0):
                                    if self.mode == "horizontal":
                                        if val == 1:
                                            print("[*] [Dial Press] -> ENTER")
                                            self._ui_update(action="ENTER")
                                            self.send_keyboard(0, HID_KEY_ENTER)
                                    else:
                                        # Rotary Dial Click -> Middle Mouse Button
                                        if val == 1:
                                            print("[*] [Dial Press] -> Middle Click Down")
                                            self._ui_update(action="MIDDLE CLICK")
                                            self.held_mouse_buttons |= 0x04
                                            self.send_mouse(buttons=self.held_mouse_buttons)
                                        else:
                                            print("[*] [Dial Release] -> Middle Click Up")
                                            self.held_mouse_buttons &= ~0x04
                                            self.send_mouse(buttons=self.held_mouse_buttons)
                                elif code in (1, KEY_BACK, KEY_BACKSPACE) and val == 1:
                                    self.toggle_mode()
                                elif code == KEY_1 and val == 1:
                                    if self.mode == "horizontal":
                                        print("[*] [Preset 1] -> ESC")
                                        self._ui_update(btn_flash=1)
                                        self.send_keyboard(0, HID_KEY_ESC)
                                    else:
                                        print("[*] [Preset 1] -> Left Click")
                                        self._ui_update(left_click=True, btn_flash=1)
                                        self.send_mouse(buttons=0x01)
                                        time.sleep(0.02)
                                        self.send_mouse(buttons=0x00)
                                elif code == KEY_2 and val == 1:
                                    if self.mode == "horizontal":
                                        print("[*] [Preset 2] -> TAB")
                                        self._ui_update(btn_flash=2)
                                        self.send_keyboard(0, HID_KEY_TAB)
                                    else:
                                        print("[*] [Preset 2] -> Right Click")
                                        self._ui_update(btn_flash=2)
                                        self.send_mouse(buttons=0x02)
                                        time.sleep(0.02)
                                        self.send_mouse(buttons=0x00)
                                elif code == KEY_3 and val == 1:
                                    print("[*] [Preset 3] -> Volume Down")
                                    self._ui_update(btn_flash=3)
                                    self.send_consumer(CONSUMER_VOL_DOWN)
                                elif code == KEY_4 and val == 1:
                                    print("[*] [Preset 4] -> Volume Up")
                                    self._ui_update(btn_flash=4)
                                    self.send_consumer(CONSUMER_VOL_UP)

                # Auto-release touch if finger lifted
                if self.touch_active and (time.time() - self.last_touch_time > 0.12):
                    self.handle_touch_up()

            except Exception:
                time.sleep(0.005)


if __name__ == "__main__":
    app = CarThingHID()
    try:
        app.run()
    except KeyboardInterrupt:
        print("\n[*] Stopping Car Thing HID...")
        sys.exit(0)