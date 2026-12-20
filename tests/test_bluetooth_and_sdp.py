import os
import sys
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from carthing_hid.bluetooth import HID_REPORT_DESCRIPTOR, BluetoothHIDServer, build_hid_sdp_record  # noqa: E402
from carthing_hid.constants import (  # noqa: E402
    CONSUMER_AC_BACK,
    HID_KEY_A,
    HID_PREFIX_DATA_INPUT,
    MOD_LEFT_CTRL,
    MOD_LEFT_SHIFT,
    REPORT_ID_CONSUMER,
    REPORT_ID_KEYBOARD,
    REPORT_ID_MOUSE,
)


class _DummySock:
    def __init__(self, incoming=None):
        self.incoming = list(incoming or [])
        self.sent = []
        self.closed = False

    def recv(self, _bufsize):
        if self.incoming:
            return self.incoming.pop(0)
        return b""

    def send(self, data):
        self.sent.append(bytes(data))
        return len(data)

    def close(self):
        self.closed = True


class TestBluetoothAndSDP(unittest.TestCase):
    def test_sdp_record_contains_descriptor_and_strict_windows_attribute_types(self):
        rec = build_hid_sdp_record()
        self.assertIn(HID_REPORT_DESCRIPTOR, rec)
        # Verify Windows hidbth.sys strict attribute types:
        # 0x0202 (HIDDeviceSubclass) = UINT8 0xC0 (\x09\x02\x02\x08\xc0)
        self.assertIn(b"\x09\x02\x02\x08\xc0", rec)
        # 0x0203 (HIDCountryCode) = UINT8 0x00 (\x09\x02\x03\x08\x00)
        self.assertIn(b"\x09\x02\x03\x08\x00", rec)
        # 0x0204 (HIDVirtualCable) = BOOLEAN True (\x09\x02\x04\x28\x01)
        self.assertIn(b"\x09\x02\x04\x28\x01", rec)
        # 0x0205 (HIDReconnectInitiate) = BOOLEAN True (\x09\x02\x05\x28\x01)
        self.assertIn(b"\x09\x02\x05\x28\x01", rec)

    def test_hid_report_senders_and_signed_clamping(self):
        srv = BluetoothHIDServer()
        sock = _DummySock()
        srv.c_intr = sock
        srv.is_connected = True

        with patch("carthing_hid.bluetooth.time.sleep"):
            # Mouse report clamps to [-127, 127] and masks two's complement bytes
            srv.send_mouse(buttons=0x01, dx=200, dy=-200, wheel=-1)
            self.assertEqual(
                sock.sent[-1], bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, 0x01, 127, (-127) & 0xFF, 0xFF])
            )

            # Keyboard report sends key-down followed by all-zero key-up
            srv.send_keyboard(MOD_LEFT_SHIFT, HID_KEY_A)
            self.assertEqual(
                sock.sent[-2:],
                [
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, MOD_LEFT_SHIFT, 0, HID_KEY_A, 0, 0, 0, 0, 0]),
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0]),
                ],
            )

            # Consumer report sends 16-bit little-endian usage ID followed by release
            srv.send_consumer(CONSUMER_AC_BACK)  # 0x0224 -> lo=0x24, hi=0x02
            self.assertEqual(
                sock.sent[-2:],
                [
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, 0x24, 0x02]),
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, 0x00, 0x00]),
                ],
            )

            # Pinch zoom sends Ctrl down -> Mouse wheel -> Ctrl up
            srv.send_ctrl_wheel(1)
            self.assertEqual(
                sock.sent[-3:],
                [
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, MOD_LEFT_CTRL, 0, 0, 0, 0, 0, 0, 0]),
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, 0, 0, 0, 1]),
                    bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0]),
                ],
            )

    def test_control_channel_handshakes(self):
        srv = BluetoothHIDServer()
        srv.is_connected = True
        ctrl_sock = _DummySock(
            incoming=[
                bytes([0x41, REPORT_ID_MOUSE]),  # GET_REPORT (Mouse)
                bytes([0x41, REPORT_ID_KEYBOARD]),  # GET_REPORT (Keyboard)
                bytes([0x41, REPORT_ID_CONSUMER]),  # GET_REPORT (Consumer)
                bytes([0x41, 0x99]),  # GET_REPORT (Invalid ID -> 0x02)
                bytes([0x60]),  # GET_PROTOCOL? Wait: 0x60 is SET_PROTOCOL -> 0x00
                bytes([0x80]),  # 0x80 -> DATA Report Protocol (\xa0\x01)
            ]
        )
        srv._control_handler(ctrl_sock)
        self.assertEqual(
            ctrl_sock.sent,
            [
                bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, 0, 0, 0, 0]),
                bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0]),
                bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_CONSUMER, 0, 0]),
                b"\x02",
                b"\x00",
                b"\xa0\x01",
            ],
        )
        self.assertFalse(srv.is_connected)

    def test_disconnect_pauses_auto_reconnect_until_explicit_connect(self):
        srv = BluetoothHIDServer()
        srv.is_connected = True
        srv.paired_host_mac = "AA:BB:CC:11:22:33"
        srv.c_ctrl = _DummySock()
        srv.c_intr = _DummySock()

        with patch("carthing_hid.bluetooth.threading.Thread"):
            srv.disconnect_current_host()
        self.assertTrue(srv.auto_reconnect_paused)
        self.assertFalse(srv.is_connected)

        # While paused, try_next_outbound will not reconnect automatically
        with (
            patch.object(srv, "get_paired_hosts", return_value=["AA:BB:CC:11:22:33"]),
            patch.object(srv, "connect_outbound") as mock_conn,
        ):
            srv.try_next_outbound()
            mock_conn.assert_not_called()

        # Marking connected clears auto_reconnect_paused
        srv._mark_connected("AA:BB:CC:11:22:33", outbound=False)
        self.assertFalse(srv.auto_reconnect_paused)

    def test_keep_bluez_skips_kill_when_running(self):
        srv = BluetoothHIDServer(keep_bluez=True)
        with (
            patch.object(srv, "_is_bluetoothd_running", return_value=True),
            patch("carthing_hid.bluetooth.subprocess.run") as mock_run,
        ):
            srv.restart_bluez_daemon()
            mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
