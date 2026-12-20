"""Bluetooth Classic HID server: stock BlueZ 5.49, SDP, PTY pairing agent, L2CAP & HID reports."""

import ctypes
import glob
import os
import select
import shutil
import socket
import struct
import subprocess
import threading
import time

try:
    import pty
except ImportError:
    pty = None

from .constants import (
    BLUETOOTHD_BIN,
    BT_SECURITY,
    BT_SECURITY_MEDIUM,
    HID_PREFIX_DATA_INPUT,
    L2CAP_PSM_CONTROL,
    L2CAP_PSM_INTERRUPT,
    MOD_LEFT_CTRL,
    REPORT_ID_CONSUMER,
    REPORT_ID_KEYBOARD,
    REPORT_ID_MOUSE,
    SOL_BLUETOOTH,
)

# Validated Combo HID Descriptor:
# 1. Keyboard (Report ID 1) with LED output report
# 2. Mouse (Report ID 2): Buttons 1-3, X, Y, Wheel
# 3. Consumer (Report ID 3): Volume Up/Down, AC Back, Media Controls
HID_REPORT_DESCRIPTOR = bytes.fromhex(
    "05010906a1018501050719e029e71500250175019508810295017508810195057501050819012905910295017503910195067508150025650507190029658100c0"
    "05010902a10185020901a1000509190129031500250175019503810275059501810105010930093109381581257f750895038106c0c0"
    "050c0901a1018503150026ff0319002aff03751095018100c0"
)


def _sdp_u8(v):
    return b"\x08" + struct.pack("!B", v)


def _sdp_u16(v):
    return b"\x09" + struct.pack("!H", v)


def _sdp_bool(v):
    return b"\x28" + struct.pack("!B", 1 if v else 0)


def _sdp_uuid16(v):
    return b"\x19" + struct.pack("!H", v)


def _sdp_text(v):
    if isinstance(v, str):
        v = v.encode("utf-8")
    if len(v) < 256:
        return b"\x25" + struct.pack("!B", len(v)) + v
    return b"\x26" + struct.pack("!H", len(v)) + v


def _sdp_seq(items):
    content = b"".join(items)
    if len(content) < 256:
        return b"\x35" + struct.pack("!B", len(content)) + content
    return b"\x36" + struct.pack("!H", len(content)) + content


def build_hid_sdp_record():
    """Build raw SDP PDU bytes for Bluetooth Classic HID 1.1 combo keyboard/mouse/consumer device."""
    return _sdp_seq(
        [
            _sdp_u16(0x0001),
            _sdp_seq([_sdp_uuid16(0x1124)]),
            _sdp_u16(0x0004),
            _sdp_seq([_sdp_seq([_sdp_uuid16(0x0100), _sdp_u16(17)]), _sdp_seq([_sdp_uuid16(0x0011)])]),
            _sdp_u16(0x0005),
            _sdp_seq([_sdp_uuid16(0x1002)]),  # BrowseGroupList: PublicBrowseRoot
            _sdp_u16(0x0006),
            _sdp_seq([_sdp_u16(0x656E), _sdp_u16(0x006A), _sdp_u16(0x0100)]),
            _sdp_u16(0x0009),
            _sdp_seq([_sdp_seq([_sdp_uuid16(0x1124), _sdp_u16(0x0100)])]),
            _sdp_u16(0x000D),
            _sdp_seq([_sdp_seq([_sdp_seq([_sdp_uuid16(0x0100), _sdp_u16(19)]), _sdp_seq([_sdp_uuid16(0x0011)])])]),
            _sdp_u16(0x0100),
            _sdp_text("Car Thing"),
            _sdp_u16(0x0101),
            _sdp_text("Car Thing Trackpad & Dial"),
            _sdp_u16(0x0102),
            _sdp_text("Spotify"),
            _sdp_u16(0x0200),
            _sdp_u16(0x0100),  # HIDDeviceReleaseNumber
            _sdp_u16(0x0201),
            _sdp_u16(0x0111),  # HIDParserVersion
            _sdp_u16(0x0202),
            _sdp_u8(0xC0),  # HIDDeviceSubclass (Combo Keyboard/Mouse)
            _sdp_u16(0x0203),
            _sdp_u8(0x00),  # HIDCountryCode
            _sdp_u16(0x0204),
            _sdp_bool(True),  # HIDVirtualCable
            _sdp_u16(0x0205),
            _sdp_bool(True),  # HIDReconnectInitiate
            _sdp_u16(0x0206),
            _sdp_seq([_sdp_seq([_sdp_u8(0x22), _sdp_text(HID_REPORT_DESCRIPTOR)])]),
            _sdp_u16(0x0207),
            _sdp_seq([_sdp_seq([_sdp_u16(0x0409), _sdp_u16(0x0100)])]),
            _sdp_u16(0x0208),
            _sdp_bool(False),  # HIDSDPDisable
            _sdp_u16(0x0209),
            _sdp_bool(False),  # HIDBatteryPower
            _sdp_u16(0x020A),
            _sdp_bool(True),  # HIDRemoteWake
            _sdp_u16(0x020B),
            _sdp_u16(0x0100),  # HIDProfileVersion
            _sdp_u16(0x020C),
            _sdp_u16(0x1F40),  # HIDSupervisionTimeout
            _sdp_u16(0x020D),
            _sdp_bool(True),  # HIDNormallyConnectable
            _sdp_u16(0x020E),
            _sdp_bool(True),  # HIDBootDevice
        ]
    )


class BluetoothHIDServer:
    """Manages BlueZ daemon, SDP HID profile, pairing agent, L2CAP links, and HID reports."""

    def __init__(
        self,
        adapter="hci0",
        base_dir="/var/lib/carthing-hid",
        device_name="Car Thing HID",
        keep_bluez=False,
        on_state_change=None,
        get_mode=None,
    ):
        self.adapter = adapter
        self.base_dir = base_dir
        self.device_name = device_name
        self.keep_bluez = bool(keep_bluez)
        self.on_state_change = on_state_change or (lambda **kwargs: None)
        self.get_mode = get_mode or (lambda: "vertical_dial_top")
        self.running = True

        self.bluez_proc = None
        self.agent_proc = None
        self.agent_master = None
        self.libbt = None
        self.sdp_session = None
        self.sdp_rec = None

        self.s_ctrl = None
        self.s_intr = None
        self.c_ctrl = None
        self.c_intr = None
        self.is_connected = False
        self.paired_host_mac = None
        self.paired_host_name = ""
        self.paired_host_is_phone = False
        self.outbound_host_idx = 0
        self.auto_reconnect_paused = False

    @staticmethod
    def _is_bluetoothd_running():
        try:
            res = subprocess.run(["pidof", "bluetoothd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return res.returncode == 0
        except Exception:
            return False

    def restart_bluez_daemon(self):
        if self.keep_bluez and self._is_bluetoothd_running():
            print("[2/5] Attaching to already-running BlueZ daemon (--keep-bluez)...", flush=True)
            return

        bt_conf = "/tmp/bt_hid_main.conf"
        print(f"[2/5] Starting stock BlueZ daemon ({BLUETOOTHD_BIN})...", flush=True)
        try:
            subprocess.run(
                ["supervisorctl", "stop", "bluetoothd"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
        except Exception:
            pass
        subprocess.run(
            ["killall", "-9", "bluetoothd", "bluetoothd_patched", "bluetoothctl"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(["rm", "-f", "/var/run/sdp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Write isolated HID BlueZ config in /tmp so stock /etc/bluetooth/main.conf stays untouched.
        # ControllerMode = dual avoids a BlueZ 5.49 NULL-deref crash in settings_changed() under bredr-only mode.
        try:
            with open(bt_conf, "w") as f:
                f.write(
                    "[General]\n"
                    "Name = Car Thing\n"
                    "Class = 0x0025c0\n"
                    "DiscoverableTimeout = 0\n"
                    "PairableTimeout = 0\n"
                    "ControllerMode = dual\n"
                )
        except Exception as e:
            print(f"      [!] Config write notice: {e}", flush=True)

        # Ensure Discoverable=true statically in BlueZ adapter settings
        try:
            adapter_mac = self._get_adapter_mac()
            settings_files = glob.glob("/var/lib/bluetooth/*/settings")
            for sf in settings_files:
                try:
                    with open(sf, "w") as f:
                        f.write(f"[General]\nDiscoverable=true\nAlias={self.device_name}\n")
                except Exception:
                    pass
            if not settings_files and adapter_mac:
                adapter_dir = f"/var/lib/bluetooth/{adapter_mac}"
                os.makedirs(adapter_dir, exist_ok=True)
                with open(f"{adapter_dir}/settings", "w") as f:
                    f.write(f"[General]\nDiscoverable=true\nAlias={self.device_name}\n")
        except Exception as e:
            print(f"      [!] Settings update: {e}", flush=True)

        # Enable Secure Connections (SC) and keep BLE advertising off so hosts discover Classic BR/EDR HID
        self._enable_secure_connections()
        time.sleep(0.3)

        try:
            self.bluez_proc = subprocess.Popen(
                [BLUETOOTHD_BIN, "-f", bt_conf, "-C", "-E", "-P", "input,dev_strategy", "-n"]
            )
            time.sleep(1.2)
            # Verify secure-conn stayed enabled after bluetoothd init (required for Windows Type=7 link keys)
            if not self._has_secure_connections():
                self._enable_secure_connections()
                time.sleep(0.3)
            print("      • Stock BlueZ daemon running in user-space HID mode.", flush=True)
        except Exception as e:
            print(f"      [!] BlueZ start notice: {e}", flush=True)

    @staticmethod
    def _has_secure_connections():
        try:
            out = subprocess.check_output(["btmgmt", "info"], text=True, stderr=subprocess.DEVNULL, timeout=2)
            for line in out.splitlines():
                if "current settings:" in line:
                    return "secure-conn" in line
        except Exception:
            pass
        return False

    @staticmethod
    def _enable_secure_connections():
        subprocess.run(["btmgmt", "power", "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.2)
        subprocess.run(["btmgmt", "sc", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["btmgmt", "advertising", "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["btmgmt", "power", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def setup_bluetooth(self):
        print("[3/5] Configuring radio, SDP HID profile & pairing agent...", flush=True)
        record = build_hid_sdp_record()

        sdp_registered = False
        try:
            self.libbt = None
            for lib_candidate in (
                "/usr/lib/libbluetooth.so",
                "/usr/lib/libbluetooth.so.3",
                "libbluetooth.so.3",
                "libbluetooth.so",
            ):
                try:
                    self.libbt = ctypes.CDLL(lib_candidate, use_errno=True)
                    break
                except OSError:
                    continue
            if self.libbt is None:
                raise OSError("libbluetooth.so(.3) not found")

            class bdaddr_t(ctypes.Structure):
                _fields_ = [("b", ctypes.c_uint8 * 6)]

            bdaddr_any = bdaddr_t((ctypes.c_uint8 * 6)(0, 0, 0, 0, 0, 0))
            bdaddr_local = bdaddr_t((ctypes.c_uint8 * 6)(0, 0, 0, 0xFF, 0xFF, 0xFF))

            self.libbt.sdp_connect.argtypes = [ctypes.POINTER(bdaddr_t), ctypes.POINTER(bdaddr_t), ctypes.c_uint32]
            self.libbt.sdp_connect.restype = ctypes.c_void_p
            self.libbt.sdp_close.argtypes = [ctypes.c_void_p]
            self.libbt.sdp_close.restype = ctypes.c_int
            self.libbt.sdp_extract_pdu.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
            self.libbt.sdp_extract_pdu.restype = ctypes.c_void_p
            self.libbt.sdp_record_register.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint8]
            self.libbt.sdp_record_register.restype = ctypes.c_int

            for _ in range(12):
                self.sdp_session = self.libbt.sdp_connect(ctypes.byref(bdaddr_any), ctypes.byref(bdaddr_local), 0)
                if self.sdp_session:
                    break
                time.sleep(0.5)

            # Purge stock AVRCP records so hosts associate solely with HID
            for h in ("0x10001", "0x10002"):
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

        subprocess.run(["hciconfig", self.adapter, "piscan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("      • Radio set to connectable & discoverable (PSCAN ISCAN).", flush=True)
        self._start_pairing_agent()

    def _start_pairing_agent(self):
        try:
            master, slave = pty.openpty()
            self.agent_master = master
            self.agent_proc = subprocess.Popen(
                ["bluetoothctl", "--agent", "NoInputNoOutput"],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                close_fds=True,
            )
            os.close(slave)

            def _agent_pump():
                buf = ""
                default_requested = False
                while self.running:
                    try:
                        r, _, _ = select.select([master], [], [], 0.5)
                        if r:
                            chunk = os.read(master, 4096)
                            if not chunk:
                                break
                            buf += chunk.decode("utf-8", "ignore")
                            if not default_requested and "Agent registered" in buf:
                                default_requested = True
                                os.write(master, b"default-agent\r\npairable on\r\n")
                            if "(yes/no)" in buf or "Authorize service" in buf or "Confirm passkey" in buf:
                                os.write(master, b"yes\r\n")
                                print("[+] Pairing agent auto-accepted request.", flush=True)
                                buf = ""
                            if len(buf) > 4096:
                                buf = buf[-1024:]
                    except Exception:
                        break

            threading.Thread(target=_agent_pump, daemon=True).start()
            print("      • BlueZ NoInputNoOutput pairing agent started.", flush=True)
        except Exception as e:
            print(f"      [!] Pairing agent notice: {e}", flush=True)

    def bind_l2cap_servers(self):
        print("[5/5] Binding L2CAP server sockets on PSM 17 & 19...")
        for attempt in range(5):
            try:
                for sock in (self.s_ctrl, self.s_intr):
                    if sock:
                        try:
                            sock.close()
                        except Exception:
                            pass

                self.s_ctrl = self._create_l2cap_listener(L2CAP_PSM_CONTROL)
                self.s_intr = self._create_l2cap_listener(L2CAP_PSM_INTERRUPT)
                break
            except OSError as e:
                if attempt < 4:
                    time.sleep(1.0)
                else:
                    raise e

        print("\n" + "=" * 68, flush=True)
        print("  [*] READY AND LISTENING FOR BLUETOOTH HID CONNECTION!", flush=True)
        print("  [*] Pair 'Car Thing HID' in your host's Bluetooth settings.", flush=True)
        print("=" * 68 + "\n", flush=True)

    @staticmethod
    def _create_l2cap_listener(psm):
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack("BB", BT_SECURITY_MEDIUM, 0))
        except Exception:
            pass
        sock.bind(("00:00:00:00:00:00", psm))
        sock.listen(1)
        return sock

    def _control_handler(self, sock):
        while self.running and sock:
            try:
                data = sock.recv(1024)
                if not data:
                    break
                msg_type = data[0] & 0xF0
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
                    sock.send(b"\xa0\x01")  # DATA: 1 (Report Protocol)
                else:
                    try:
                        sock.send(b"\x00")  # HANDSHAKE SUCCESS
                    except Exception:
                        pass
            except Exception:
                break

        print("[!] Control channel closed.", flush=True)
        self.is_connected = False
        self.paired_host_name = ""
        self.on_state_change(connected=False, host_name="")
        self.c_ctrl = None
        if self.c_intr:
            try:
                self.c_intr.close()
            except Exception:
                pass
            self.c_intr = None

    def check_inbound_connection(self):
        if not self.c_ctrl and self.s_ctrl:
            try:
                r, _, _ = select.select([self.s_ctrl], [], [], 0.001)
                if r:
                    self.c_ctrl, ctrl_peer = self.s_ctrl.accept()
                    print(f"[+] Host connected to Control Channel (PSM 17) from: {ctrl_peer[0]}", flush=True)
                    self.paired_host_mac = ctrl_peer[0]
                    threading.Thread(target=self._control_handler, args=(self.c_ctrl,), daemon=True).start()
            except Exception as e:
                print(f"[-] Control accept error: {e}", flush=True)

        if not self.c_intr and self.s_intr:
            try:
                r, _, _ = select.select([self.s_intr], [], [], 0.001)
                if r:
                    self.c_intr, intr_peer = self.s_intr.accept()
                    print(f"[+] Host connected to Interrupt Channel (PSM 19) from: {intr_peer[0]}", flush=True)
            except Exception as e:
                print(f"[-] Interrupt accept error: {e}", flush=True)

        if self.c_ctrl and self.c_intr and not self.is_connected:
            self._mark_connected(self.paired_host_mac, outbound=False)
            return True
        return False

    def _mark_connected(self, host_mac, outbound=False):
        self.is_connected = True
        self.auto_reconnect_paused = False
        self.paired_host_name = self._get_host_name(host_mac)
        self.paired_host_is_phone = self._is_phone_host(host_mac)
        self.on_state_change(
            connected=True, host_mac=host_mac or "", host_name=self.paired_host_name, action="CONNECTED"
        )
        kind = "Outbound Connection" if outbound else "Connection"
        print("\n" + "=" * 68, flush=True)
        print(f"  [SUCCESS] Bluetooth HID {kind} ESTABLISHED to {self.paired_host_name} ({host_mac})!", flush=True)
        print(f"            Active Orientation: {self.get_mode().upper()}", flush=True)
        print("            Swipe screen to move cursor. Spin dial to scroll.", flush=True)
        print("=" * 68 + "\n", flush=True)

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

    @staticmethod
    def _is_phone_host(mac):
        if not mac:
            return False
        try:
            for info_path in glob.glob(f"/var/lib/bluetooth/*/{mac.upper()}/info"):
                with open(info_path, "r") as f:
                    for line in f:
                        if line.startswith("Class="):
                            cls = int(line.split("=", 1)[1].strip(), 16)
                            return ((cls >> 8) & 0x1F) == 0x02  # Major Device Class 0x02 = Phone
        except Exception:
            pass
        return False

    @staticmethod
    def _get_host_name(mac):
        if not mac:
            return ""
        try:
            for info_path in glob.glob(f"/var/lib/bluetooth/*/{mac.upper()}/info"):
                with open(info_path, "r") as f:
                    for line in f:
                        if line.startswith("Name="):
                            name = line.split("=", 1)[1].strip()
                            if name:
                                return name
        except Exception:
            pass
        return mac

    def list_paired_devices(self):
        """Return metadata for all paired Bluetooth hosts for the on-screen BT picker."""
        devices = []
        connected_mac = (self.paired_host_mac or "").upper() if self.is_connected else ""
        try:
            adapter_mac = self._get_adapter_mac()
            pattern = (
                f"/var/lib/bluetooth/{adapter_mac}/??:??:??:??:??:??/info"
                if adapter_mac
                else "/var/lib/bluetooth/??:??:??:??:??:??/??:??:??:??:??:??/info"
            )
            paths = sorted(glob.glob(pattern), key=lambda p: os.path.getmtime(p), reverse=True)
            for info_path in paths:
                try:
                    with open(info_path, "r") as f:
                        if "[LinkKey]" not in f.read():
                            continue
                    mac = os.path.basename(os.path.dirname(info_path)).upper()
                    devices.append(
                        {
                            "mac": mac,
                            "name": self._get_host_name(mac),
                            "is_phone": self._is_phone_host(mac),
                            "connected": mac == connected_mac,
                        }
                    )
                except Exception:
                    pass
        except Exception:
            pass
        # Keep currently connected host at the top
        devices.sort(key=lambda d: (not d["connected"],))
        return devices

    def connect_to_host(self, target_mac, on_done=None):
        """Switch to or connect to a specific paired host asynchronously."""
        target = target_mac.upper()
        self.auto_reconnect_paused = False

        def _worker():
            if self.is_connected and (self.paired_host_mac or "").upper() == target:
                if on_done:
                    on_done()
                return
            if self.is_connected:
                self.disconnect_current_host(pause_reconnect=False)
                time.sleep(0.5)
            self.on_state_change(action=f"Connecting to {self._get_host_name(target)}...")
            self.connect_outbound(target)
            if not self.is_connected:
                self.on_state_change(action="Connect failed (host unreachable)")
            if on_done:
                on_done()

        threading.Thread(target=_worker, daemon=True).start()

    def forget_host(self, target_mac, on_done=None):
        """Disconnect and unpair/forget a paired Bluetooth host asynchronously."""
        target = target_mac.upper()

        def _worker():
            if self.is_connected and (self.paired_host_mac or "").upper() == target:
                self.disconnect_current_host(pause_reconnect=True)
                time.sleep(0.3)
            try:
                if self.agent_master:
                    os.write(self.agent_master, f"remove {target}\n".encode("utf-8"))
                    time.sleep(0.4)
            except Exception:
                pass
            for dev_dir in glob.glob(f"/var/lib/bluetooth/*/{target}"):
                try:
                    shutil.rmtree(dev_dir, ignore_errors=True)
                except Exception:
                    pass
            print(f"[*] Forgot Bluetooth device {target}", flush=True)
            self.on_state_change(action=f"Forgot {target}")
            if on_done:
                on_done()

        threading.Thread(target=_worker, daemon=True).start()

    def get_paired_hosts(self):
        hosts = []
        try:
            adapter_mac = self._get_adapter_mac()
            pattern = (
                f"/var/lib/bluetooth/{adapter_mac}/??:??:??:??:??:??/info"
                if adapter_mac
                else "/var/lib/bluetooth/??:??:??:??:??:??/??:??:??:??:??:??/info"
            )
            paths = sorted(glob.glob(pattern), key=lambda p: os.path.getmtime(p), reverse=True)
            for info_path in paths:
                try:
                    mac = os.path.basename(os.path.dirname(info_path)).upper()
                    with open(info_path, "r") as f:
                        if "[LinkKey]" in f.read():
                            hosts.append(mac)
                except Exception:
                    pass
        except Exception:
            pass
        return hosts

    def try_next_outbound(self):
        if self.auto_reconnect_paused:
            return
        hosts = self.get_paired_hosts()
        if not hosts:
            return
        target_mac = hosts[self.outbound_host_idx % len(hosts)]
        self.outbound_host_idx = (self.outbound_host_idx + 1) % len(hosts)
        self.connect_outbound(target_mac)

    def disconnect_current_host(self, pause_reconnect=True):
        mac = self.paired_host_mac
        if not mac and not self.is_connected:
            return
        if pause_reconnect:
            self.auto_reconnect_paused = True
        if mac:
            print(f"[*] Disconnecting {self.paired_host_name or mac}...", flush=True)
        self.is_connected = False
        self.paired_host_name = ""
        for attr in ("c_ctrl", "c_intr"):
            sock = getattr(self, attr)
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.on_state_change(connected=False, host_name="", btn_held=None)

        if mac:

            def _drop_acl(target):
                try:
                    subprocess.run(
                        ["hcitool", "dc", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2
                    )
                except Exception:
                    pass
                try:
                    if self.agent_master:
                        os.write(self.agent_master, f"disconnect {target}\n".encode("utf-8"))
                except Exception:
                    pass

            threading.Thread(target=_drop_acl, args=(mac,), daemon=True).start()

    def connect_outbound(self, target_mac):
        if self.is_connected or self.c_ctrl or self.c_intr:
            return
        try:
            c = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            try:
                c.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack("BB", BT_SECURITY_MEDIUM, 0))
            except Exception:
                pass
            c.settimeout(3.5)
            c.connect((target_mac, L2CAP_PSM_CONTROL))
            c.settimeout(None)
            self.c_ctrl = c
            self.paired_host_mac = target_mac
            threading.Thread(target=self._control_handler, args=(self.c_ctrl,), daemon=True).start()

            i = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            try:
                i.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack("BB", BT_SECURITY_MEDIUM, 0))
            except Exception:
                pass
            i.settimeout(3.5)
            i.connect((target_mac, L2CAP_PSM_INTERRUPT))
            i.settimeout(None)
            self.c_intr = i

            self._mark_connected(target_mac, outbound=True)
        except Exception:
            for attr in ("c_ctrl", "c_intr"):
                sock = getattr(self, attr)
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass
                    setattr(self, attr, None)

    # ---------------- HID Report Senders ----------------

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
        up = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0])
        try:
            self.c_intr.send(down)
            time.sleep(0.015)
            self.c_intr.send(up)
        except Exception:
            self.is_connected = False

    def send_ctrl_wheel(self, wheel_step):
        if not self.is_connected or not self.c_intr:
            return
        ctrl_down = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, MOD_LEFT_CTRL, 0, 0, 0, 0, 0, 0, 0])
        ctrl_up = bytes([HID_PREFIX_DATA_INPUT, REPORT_ID_KEYBOARD, 0, 0, 0, 0, 0, 0, 0, 0])
        wheel_pkt = bytes(
            [HID_PREFIX_DATA_INPUT, REPORT_ID_MOUSE, 0, 0, 0, max(-127, min(127, int(wheel_step))) & 0xFF]
        )
        try:
            self.c_intr.send(ctrl_down)
            time.sleep(0.008)
            self.c_intr.send(wheel_pkt)
            time.sleep(0.008)
            self.c_intr.send(ctrl_up)
        except Exception:
            self.is_connected = False
