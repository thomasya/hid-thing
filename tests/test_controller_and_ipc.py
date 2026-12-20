import base64
import json
import os
import socket
import struct
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for p in (SRC_DIR, SCRIPTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import run_hid  # noqa: E402

from carthing_hid.constants import (  # noqa: E402
    CONSUMER_AC_BACK,
    CONSUMER_VOL_DOWN,
    CONSUMER_VOL_UP,
    EV_KEY,
    EV_REL,
    HID_KEY_C,
    HID_KEY_ENTER,
    HID_KEY_ESC,
    HID_KEY_RIGHT,
    HID_KEY_V,
    HID_KEY_Z,
    KEY_1,
    KEY_2,
    KEY_3,
    KEY_4,
    KEY_ENTER,
    KEY_ESC_BTN,
    KEY_MUTE_BTN,
    MOD_LEFT_CTRL,
    MOD_LEFT_SHIFT,
    MODE_BT_MENU,
    MODE_HORIZONTAL_PAD,
    MODE_KEYBOARD,
    MODE_VERTICAL_PAD,
    REL_HWHEEL,
)
from carthing_hid.controller import CarThingHID, parse_evdev_events  # noqa: E402


def _recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Socket closed early")
        buf.extend(chunk)
    return bytes(buf)


def _ws_connect(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    req = (
        f"GET / HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(req.encode("ascii"))
    buf = bytearray()
    while not buf.endswith(b"\r\n\r\n"):
        b = sock.recv(1)
        if not b:
            raise ConnectionError("Handshake closed early")
        buf.extend(b)
    assert b"101 Switching Protocols" in buf
    return sock


def _ws_recv_json(sock):
    hdr = _recv_exact(sock, 2)
    length = hdr[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    data = _recv_exact(sock, length)
    return json.loads(data.decode("utf-8"))


def _ws_send_json(sock, obj):
    payload = json.dumps(obj).encode("utf-8")
    mask = b"\x12\x34\x56\x78"
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    n = len(payload)
    if n < 126:
        hdr = bytes([0x81, 0x80 | n])
    else:
        hdr = b"\x81" + bytes([0x80 | 126]) + struct.pack("!H", n)
    sock.sendall(hdr + mask + masked)


class TestControllerAndIPC(unittest.TestCase):
    def _make_app(self, ui_mode="headless", ipc_port=0):
        app = CarThingHID(base_dir=REPO_ROOT, ui_mode=ui_mode, ipc_port=ipc_port, enable_evdev=False, standalone=True)
        self.mouse_calls = []
        self.kbd_calls = []
        self.consumer_calls = []
        app.bt.is_connected = True
        app.bt.send_mouse = lambda buttons=0, dx=0, dy=0, wheel=0: self.mouse_calls.append(
            (buttons, int(dx), int(dy), int(wheel))
        )
        app.bt.send_keyboard = lambda mods=0, code=0: self.kbd_calls.append((mods, code))
        app.bt.send_consumer = lambda usage: self.consumer_calls.append(usage)
        return app

    def test_parse_evdev_events_and_cli_defaults(self):
        raw = struct.pack("=llHHi", 1, 2, EV_KEY, KEY_1, 1) + struct.pack("=llHHi", 1, 3, EV_REL, REL_HWHEEL, -1)
        events = parse_evdev_events(raw + b"\xff")  # trailing partial byte ignored safely
        self.assertEqual(events, [(EV_KEY, KEY_1, 1), (EV_REL, REL_HWHEEL, -1)])

        args = run_hid.build_arg_parser().parse_args(["--standalone"])
        self.assertTrue(args.standalone)
        self.assertEqual(args.ui, "wayland")
        self.assertFalse(args.no_evdev)
        self.assertFalse(args.keep_bluez)

    def test_three_mode_cycle_and_bt_menu_return(self):
        app = self._make_app()
        self.assertEqual(app.mode, MODE_VERTICAL_PAD)
        app._handle_button_event(EV_KEY, KEY_ESC_BTN, 1)
        self.assertEqual(app.mode, MODE_HORIZONTAL_PAD)
        app._handle_button_event(EV_KEY, KEY_ESC_BTN, 1)
        self.assertEqual(app.mode, MODE_KEYBOARD)

        # Opening BT menu remembers previous mode, and Back returns to Keyboard!
        app.open_bt_menu()
        self.assertEqual(app.mode, MODE_BT_MENU)
        app._handle_button_event(EV_KEY, KEY_ESC_BTN, 1)
        self.assertEqual(app.mode, MODE_KEYBOARD)

    def test_buttons_and_dial_in_trackpad_and_keyboard_modes(self):
        app = self._make_app()

        # Trackpad mode: Holdable LCLK + Dial scroll + Dial middle click + Vol-/Vol+ + Smart Esc/Back
        app._handle_button_event(EV_KEY, KEY_1, 1)
        self.assertEqual(app.held_mouse_buttons, 0x01)
        app._handle_dial_event(EV_REL, 1)  # scroll while holding LCLK preserves held button
        self.assertEqual(self.mouse_calls[-1], (0x01, 0, 0, -1))
        app._handle_button_event(EV_KEY, KEY_1, 0)
        self.assertEqual(app.held_mouse_buttons, 0x00)

        app._handle_button_event(EV_KEY, KEY_3, 1)
        app._handle_button_event(EV_KEY, KEY_4, 1)
        self.assertEqual(self.consumer_calls[-2:], [CONSUMER_VOL_DOWN, CONSUMER_VOL_UP])

        # Smart 5th side button: PC -> ESC, Phone -> Consumer AC Back
        app.bt.paired_host_is_phone = False
        app._handle_button_event(EV_KEY, KEY_MUTE_BTN, 1)
        self.assertEqual(self.kbd_calls[-1], (0, HID_KEY_ESC))
        app.bt.paired_host_is_phone = True
        app._handle_button_event(EV_KEY, KEY_MUTE_BTN, 1)
        self.assertEqual(self.consumer_calls[-1], CONSUMER_AC_BACK)

        # Keyboard mode: P1/P2 Copy/Paste, Shift+P1 Undo, latched Shift + Dial -> Shift+Right Arrow, Dial Press -> Enter
        app.mode = MODE_KEYBOARD
        app._handle_button_event(EV_KEY, KEY_1, 1)
        app._handle_button_event(EV_KEY, KEY_2, 1)
        self.assertEqual(self.kbd_calls[-2:], [(MOD_LEFT_CTRL, HID_KEY_C), (MOD_LEFT_CTRL, HID_KEY_V)])

        app.kbd.shift = True
        app.kbd.shift_locked = False
        app._handle_button_event(EV_KEY, KEY_1, 1)
        self.assertEqual(self.kbd_calls[-1], (MOD_LEFT_CTRL, HID_KEY_Z))
        self.assertFalse(app.kbd.shift)  # one-shot shift consumed

        app.kbd.shift = True
        app.kbd.shift_locked = True
        app._handle_dial_event(EV_REL, 1)
        app._handle_button_event(EV_KEY, KEY_ENTER, 1)
        self.assertEqual(self.kbd_calls[-2:], [(MOD_LEFT_SHIFT, HID_KEY_RIGHT), (0, HID_KEY_ENTER)])

    def test_pause_resume_and_live_websocket_ipc_bridge(self):
        app = self._make_app(ui_mode="ws-ipc", ipc_port=0)
        app.start_ui()
        self.assertIsNotNone(app.ui)
        port = app.ui.bound_port

        ws = _ws_connect(port)
        try:
            init_state = _ws_recv_json(ws)
            self.assertEqual(init_state["type"], "state")
            self.assertTrue(init_state["active"])
            self.assertEqual(init_state["mode"], MODE_VERTICAL_PAD)

            # Toggle mode over WebSocket -> broadcasts updated mode
            _ws_send_json(ws, {"cmd": "toggle_mode"})
            st2 = _ws_recv_json(ws)
            self.assertEqual(st2["mode"], MODE_HORIZONTAL_PAD)

            # Hold LCLK via IPC button injection, then pause -> automatically releases held mouse button!
            _ws_send_json(ws, {"cmd": "input_button", "id": 1, "down": True})
            _ = _ws_recv_json(ws)
            self.assertEqual(app.held_mouse_buttons, 0x01)

            _ws_send_json(ws, {"cmd": "pause"})
            st_paused = _ws_recv_json(ws)
            self.assertFalse(st_paused["active"])
            self.assertEqual(app.held_mouse_buttons, 0x00)
            self.assertEqual(self.mouse_calls[-1], (0x00, 0, 0, 0))

            # Input while paused is ignored
            count_before = len(self.mouse_calls)
            app.inject_dial(1)
            self.assertEqual(len(self.mouse_calls), count_before)

            # Resume re-enables input
            _ws_send_json(ws, {"cmd": "resume"})
            st_resumed = _ws_recv_json(ws)
            self.assertTrue(st_resumed["active"])

            _ws_send_json(ws, {"cmd": "input_touch", "raw_x": 240, "raw_y": 400, "down": True})
            _ws_send_json(ws, {"cmd": "input_touch", "down": False})
            # Tap-up emits left_click=True followed by left_click=False/touch_active=False
            st_click = _ws_recv_json(ws)
            self.assertTrue(st_click["left_click"])
            _ = _ws_recv_json(ws)
            self.assertIn((0x01, 0, 0, 0), self.mouse_calls)

            # Live config update over IPC restricts enabled modes cleanly
            _ws_send_json(
                ws,
                {
                    "cmd": "update_config",
                    "config": {
                        "device_name": "Updated HID",
                        "modes": {"vertical_touchpad": False, "horizontal_touchpad": False, "keyboard": True},
                    },
                },
            )
            st_cfg = _ws_recv_json(ws)
            self.assertEqual(st_cfg["device_name"], "Updated HID")
            self.assertEqual(st_cfg["mode"], MODE_KEYBOARD)
        finally:
            ws.close()
            app.ui.close()

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "AF_UNIX not available")
    def test_unix_domain_socket_ipc_bridge(self):
        sock_path = os.path.join(os.environ.get("TEMP", "/tmp"), f"ct_hid_test_{os.getpid()}.sock")
        app = CarThingHID(base_dir=REPO_ROOT, ui_mode="sock", ipc_sock=sock_path, enable_evdev=False, standalone=True)
        app.start_ui()
        self.assertIsNotNone(app.ui)
        cli = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cli.settimeout(3.0)
        cli.connect(sock_path)
        try:
            f = cli.makefile("r", encoding="utf-8")
            init = json.loads(f.readline())
            self.assertEqual(init["type"], "state")
            self.assertEqual(init["mode"], MODE_VERTICAL_PAD)
            cli.sendall(b'{"cmd":"toggle_mode"}\n')
            nxt = json.loads(f.readline())
            self.assertEqual(nxt["mode"], MODE_HORIZONTAL_PAD)
            f.close()
        finally:
            cli.close()
            app.ui.close()


if __name__ == "__main__":
    unittest.main()
