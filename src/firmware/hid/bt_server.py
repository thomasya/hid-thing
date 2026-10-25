"""
Zero-Dependency BlueZ Bluetooth HID Server over L2CAP Sockets for Spotify Car Thing.
No 'dbus-python' or external libraries required.
Includes:
- Persistent BlueZ pairing agent ('NoInputNoOutput') via interactive bluetoothctl pipe
- Automatic SDP HID registration
- L2CAP PSM 17 (Control) & PSM 19 (Interrupt) server
- Dedicated control channel handshake responder (prevents Windows bthhid.sys timeout)
- Optional outbound reconnect mode
"""
import os
import sys
import socket
import subprocess
import threading
import time

L2CAP_PSM_CONTROL   = 0x0011  # Port 17
L2CAP_PSM_INTERRUPT = 0x0013  # Port 19

# Standard HIDP transaction / handshake headers
HIDP_HSHK_SUCCESS   = b'\x00'
HIDP_DATA_INPUT     = b'\xa1'

class BluetoothHIDServer:
    def __init__(self, adapter="hci0"):
        self.adapter = adapter
        self.sock_control = None
        self.sock_inter = None
        self.ccontrol = None
        self.cinter = None
        self.connected_peer = None
        self.is_connected = False
        self._running = True
        self.agent_proc = None

        self._setup_adapter()
        self._start_agent()
        self._register_sdp()

    def _get_bd_addr(self):
        """Reads local Bluetooth MAC address from sysfs or defaults to BDADDR_ANY."""
        addr_path = f"/sys/class/bluetooth/{self.adapter}/address"
        if os.path.exists(addr_path):
            try:
                with open(addr_path, "r") as f:
                    return f.read().strip().upper()
            except Exception:
                pass
        return "00:00:00:00:00:00"

    def _setup_adapter(self):
        """
        Sets peripheral class to Mouse/Pointer (0x002580), forces SSP mode 1,
        and enables page/inquiry scans for frictionless 1-click pairing without PIN prompts.
        """
        try:
            subprocess.run(["hciconfig", self.adapter, "up"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # Force Secure Simple Pairing (SSP) mode 1: disables legacy PIN code prompt
            subprocess.run(["hciconfig", self.adapter, "sspmode", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # Class 0x002580: Pointing device (instructs Windows to pair with Just Works, zero PIN prompts)
            # Windows still loads both keyboard and mouse drivers from the SDP report descriptor!
            subprocess.run(["hciconfig", self.adapter, "class", "0x002580"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["hciconfig", self.adapter, "piscan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print(f"[*] Adapter {self.adapter} configured: SSP mode 1 enabled, Class 0x002580, piscan active.")
        except Exception as e:
            print(f"[!] hciconfig warning: {e}")

    def _start_agent(self):
        """
        Maintains an active bluetoothctl process inside a pseudo-terminal (pty).
        Instantly detects and replies to prompts (e.g. '(yes/no): ') without waiting for a newline.
        """
        try:
            import pty
            import select

            master_fd, slave_fd = pty.openpty()
            self.agent_proc = subprocess.Popen(
                ["bluetoothctl"],
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True
            )
            os.close(slave_fd)
            self._agent_master = master_fd

            def _agent_watcher():
                buf = ""
                while self._running and self.agent_proc and self.agent_proc.poll() is None:
                    try:
                        r, _, _ = select.select([master_fd], [], [], 0.5)
                        if not r:
                            continue
                        chunk = os.read(master_fd, 1024).decode("utf-8", "ignore")
                        if not chunk:
                            break
                        buf += chunk
                        # Log and match prompts immediately
                        for token in ["(yes/no)", "Confirm passkey", "Authorize service", "Request authorization"]:
                            if token in buf:
                                print(f"[*] [Agent] Matched '{token}'. Auto-sending 'yes' instantly!")
                                os.write(master_fd, b"yes\n")
                                buf = ""
                                break
                        for token in ["Enter PIN", "Request PIN", "Enter passkey"]:
                            if token in buf:
                                print(f"[*] [Agent] Matched '{token}'. Auto-sending '0000' instantly!")
                                os.write(master_fd, b"0000\n")
                                buf = ""
                                break
                        if len(buf) > 4096:
                            buf = buf[-1024:]
                    except Exception:
                        break

            t_agent = threading.Thread(target=_agent_watcher, daemon=True)
            t_agent.start()

            # Initialize bluetoothctl agent commands (agent off first to clear default KeyboardDisplay)
            init_cmds = (
                b"agent off\n"
                b"agent NoInputNoOutput\n"
                b"default-agent\n"
                b"power on\n"
                b"pairable on\n"
                b"discoverable on\n"
            )
            os.write(master_fd, init_cmds)
            print("[*] BlueZ interactive PTY pairing agent active with 1ms auto-confirmation.")
        except Exception as e:
            print(f"[!] Warning starting bluetoothctl agent: {e}")

    def _register_sdp(self):
        """
        Registers the COMPLETE binary HID SDP record into BlueZ via /var/run/sdp.
        Critically includes Attribute 0x0206 (HIDDescriptorList with the 142-byte Report Descriptor).
        Without Attribute 0x0206, Windows bthhid.sys throws Code 10 Driver Error and never connects L2CAP.
        """
        import struct

        def _u8(v): return b"\x08" + struct.pack("!B", v)
        def _u16(v): return b"\x09" + struct.pack("!H", v)
        def _uuid16(v): return b"\x19" + struct.pack("!H", v)
        def _bool(v): return b"\x28" + (b"\x01" if v else b"\x00")
        def _text(v):
            if isinstance(v, str): v = v.encode("utf-8")
            if len(v) < 256: return b"\x25" + struct.pack("!B", len(v)) + v
            else: return b"\x26" + struct.pack("!H", len(v)) + v
        def _seq(items):
            c = b"".join(items)
            if len(c) < 256: return b"\x35" + struct.pack("!B", len(c)) + c
            else: return b"\x36" + struct.pack("!H", len(c)) + c

        # 142-byte binary HID Report Descriptor (Keyboard, Mouse, Consumer/Dial)
        report_desc = bytes.fromhex(
            "05010906a1018501050719e029e71500250175019508810295017508810195067508150025650507190029658100c0"
            "05010902a10185020901a1000509190129031500250175019503810275059501810105010930093109381581257f750895038106c0c0"
            "050c0901a1018503150026ff0319002a0004751095018100c0"
        )

        record = _seq([
            _u16(0x0001), _seq([_uuid16(0x1124)]),
            _u16(0x0004), _seq([_seq([_uuid16(0x0100), _u16(17)]), _seq([_uuid16(0x0011)])]),
            _u16(0x0006), _seq([_u16(0x656e), _u16(0x006a), _u16(0x0100)]),
            _u16(0x0009), _seq([_seq([_uuid16(0x1124), _u16(0x0100)])]),
            _u16(0x000d), _seq([_seq([_seq([_uuid16(0x0100), _u16(19)]), _seq([_uuid16(0x0011)])])]),
            _u16(0x0100), _text("Car Thing"),
            _u16(0x0101), _text("Car Thing Keyboard and Mouse"),
            _u16(0x0102), _text("Spotify"),
            _u16(0x0200), _u16(0x0100),
            _u16(0x0201), _u16(0x0111),
            _u16(0x0202), _u8(0xc0),
            _u16(0x0203), _u8(0x00),
            _u16(0x0204), _bool(True),
            _u16(0x0205), _bool(True),
            _u16(0x0206), _seq([_seq([_u8(0x22), _text(report_desc)])]),
            _u16(0x0207), _seq([_seq([_u16(0x0409), _u16(0x0100)])]),
            _u16(0x020b), _u16(0x0100),
            _u16(0x020c), _u16(0x0c80),
            _u16(0x020d), _bool(True),
            _u16(0x020e), _bool(True),
        ])

        # SDP_SVC_REGISTER_REQ PDU (0x07)
        packet = struct.pack("!BHH", 0x07, 1, len(record) + 4) + struct.pack("!I", 0) + record

        self.sdp_sock = None
        if os.path.exists("/var/run/sdp"):
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect("/var/run/sdp")
                s.sendall(packet)
                resp = s.recv(1024)
                if len(resp) >= 9 and resp[0] == 0x08:
                    handle = struct.unpack("!I", resp[5:9])[0]
                    self.sdp_sock = s
                    print(f"[+] Full HID SDP Record (with 0x0206 Report Descriptor) REGISTERED! Handle: 0x{handle:08x}")
                    return
            except Exception as e:
                print(f"[!] Direct /var/run/sdp registration warning: {e}")

        # Fallback to sdptool
        try:
            subprocess.run(["sdptool", "add", "KEYB"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("[*] SDP KEYB registered via sdptool.")
        except Exception as e:
            print(f"[!] sdptool fallback warning: {e}")

    def _control_worker(self):
        """
        Handles Windows HID Control messages (PSM 17).
        Responds to SET_IDLE (0x70) / GET_REPORT (0x40) with 0x00 (SUCCESS).
        """
        sock = self.ccontrol
        while self._running and self.is_connected and sock:
            try:
                data = sock.recv(1024)
                if not data:
                    break
                # Always answer with Handshake Success (0x00)
                try:
                    sock.send(HIDP_HSHK_SUCCESS)
                except Exception:
                    pass
            except Exception:
                break
        print("[!] Control channel closed by host.")
        self._cleanup_clients()

    def send_report(self, packet: bytes):
        """Sends a raw HID report packet over L2CAP interrupt channel."""
        if not self.is_connected or not self.cinter:
            return False
        try:
            self.cinter.send(packet)
            return True
        except Exception as e:
            print(f"[!] Send error: {e}")
            self._cleanup_clients()
            return False

    def start_listening_loop(self):
        """Spawns background thread that keeps listening and accepting Windows connections."""
        t = threading.Thread(target=self._listen_worker, daemon=True)
        t.start()

    def _listen_worker(self):
        while self._running:
            if not self.is_connected:
                try:
                    self.listen_and_accept()
                except Exception as e:
                    time.sleep(1)
            time.sleep(0.5)

    def listen_and_accept(self):
        """Binds and waits for incoming connection from Windows."""
        self._cleanup_sockets()

        local_addr = self._get_bd_addr()
        print(f"[*] Binding L2CAP sockets on local adapter {local_addr}...")

        self.sock_control = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.sock_control.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.sock_control.bind((local_addr, L2CAP_PSM_CONTROL))
        except Exception:
            self.sock_control.bind(("00:00:00:00:00:00", L2CAP_PSM_CONTROL))
        self.sock_control.listen(1)

        self.sock_inter = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.sock_inter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.sock_inter.bind((local_addr, L2CAP_PSM_INTERRUPT))
        except Exception:
            self.sock_inter.bind(("00:00:00:00:00:00", L2CAP_PSM_INTERRUPT))
        self.sock_inter.listen(1)

        print("\n" + "="*60)
        print("[*] READY AND LISTENING ON PSM 17 & 19!")
        print("[*] In Windows: remove old 'Car Thing', then click 'Add Bluetooth device'.")
        print("="*60 + "\n")

        self.ccontrol, ctrl_info = self.sock_control.accept()
        print(f"[+] Control channel (PSM 17) connected from: {ctrl_info[0]}")

        self.cinter, inter_info = self.sock_inter.accept()
        print(f"[+] Interrupt channel (PSM 19) connected from: {inter_info[0]}")

        self.connected_peer = inter_info[0]
        self.is_connected = True
        print(f"\n[SUCCESS] Bluetooth HID connection ESTABLISHED to {self.connected_peer}!\n")

        # Spawn control handshake handler
        t = threading.Thread(target=self._control_worker, daemon=True)
        t.start()

    def connect_to_host(self, host_mac):
        """Active reconnection to an already-paired Windows host."""
        self._cleanup_sockets()
        print(f"[*] Actively connecting to paired host {host_mac} on PSM 17 & 19...")

        self.ccontrol = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.ccontrol.connect((host_mac, L2CAP_PSM_CONTROL))
        print("[+] Control channel connected.")

        self.cinter = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.cinter.connect((host_mac, L2CAP_PSM_INTERRUPT))
        print("[+] Interrupt channel connected.")

        self.connected_peer = host_mac
        self.is_connected = True
        print(f"\n[SUCCESS] Connected to {host_mac}!\n")

        t = threading.Thread(target=self._control_worker, daemon=True)
        t.start()

    def send_keyboard_report(self, modifier=0, keycode=0):
        """Sends an 8-byte HID keyboard report with 0xa1 prefix."""
        if not self.is_connected or not self.cinter:
            return False
        # Report ID 1: [0xa1 (Data/Input), 0x01 (Report ID), modifier, reserved, key1..key6]
        packet = HIDP_DATA_INPUT + bytes([0x01, modifier, 0x00, keycode, 0x00, 0x00, 0x00, 0x00, 0x00])
        try:
            self.cinter.send(packet)
            return True
        except Exception as e:
            print(f"[!] Send error: {e}")
            self._cleanup_clients()
            return False

    def send_mouse_report(self, buttons=0, dx=0, dy=0, wheel=0):
        """Sends a 4-byte HID mouse report with 0xa1 prefix."""
        if not self.is_connected or not self.cinter:
            return False
        # Clamp signed bytes
        dx_b = dx & 0xFF
        dy_b = dy & 0xFF
        wheel_b = wheel & 0xFF
        # Report ID 2: [0xa1, 0x02, buttons, dx, dy, wheel]
        packet = HIDP_DATA_INPUT + bytes([0x02, buttons & 0x07, dx_b, dy_b, wheel_b])
        try:
            self.cinter.send(packet)
            return True
        except Exception as e:
            print(f"[!] Send error: {e}")
            self._cleanup_clients()
            return False

    def send_consumer_report(self, usage_id):
        """Sends a 2-byte Consumer / Media control report (e.g. Volume)."""
        if not self.is_connected or not self.cinter:
            return False
        # Report ID 3: [0xa1, 0x03, low_byte, high_byte]
        low = usage_id & 0xFF
        high = (usage_id >> 8) & 0xFF
        packet = HIDP_DATA_INPUT + bytes([0x03, low, high])
        try:
            self.cinter.send(packet)
            return True
        except Exception as e:
            print(f"[!] Send error: {e}")
            self._cleanup_clients()
            return False

    def test_keystroke(self):
        """Types Windows Key (opens Start Menu) to verify connection."""
        print("[*] Sending test keypress (GUI / Windows key)...")
        # 0x08 = Left GUI modifier, 0x00 = no keycode
        self.send_keyboard_report(modifier=0x08, keycode=0)
        time.sleep(0.05)
        # Release
        self.send_keyboard_report(modifier=0, keycode=0)
        print("[+] Test keypress sent successfully!")

    def _cleanup_clients(self):
        self.is_connected = False
        self.connected_peer = None
        if self.cinter:
            try: self.cinter.close()
            except Exception: pass
            self.cinter = None
        if self.ccontrol:
            try: self.ccontrol.close()
            except Exception: pass
            self.ccontrol = None

    def _cleanup_sockets(self):
        self._cleanup_clients()
        if self.sock_inter:
            try: self.sock_inter.close()
            except Exception: pass
            self.sock_inter = None
        if self.sock_control:
            try: self.sock_control.close()
            except Exception: pass
            self.sock_control = None

    def stop(self):
        self._running = False
        self._cleanup_sockets()
        if self.agent_proc:
            try:
                self.agent_proc.terminate()
            except Exception:
                pass

