"""Zero-dependency localhost WebSocket & Unix domain socket IPC UI/control bridge."""

import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time

from .. import APP_VERSION
from ..constants import MODE_HORIZONTAL_PAD, MODE_KEYBOARD, MODE_VERTICAL_PAD
from .base import UIAdapter

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _encode_ws_text_frame(text):
    payload = text.encode("utf-8")
    n = len(payload)
    if n < 126:
        hdr = bytes([0x81, n])
    elif n < 65536:
        hdr = b"\x81\x7e" + struct.pack("!H", n)
    else:
        hdr = b"\x81\x7f" + struct.pack("!Q", n)
    return hdr + payload


def _recv_exact(conn, size):
    buf = bytearray()
    while len(buf) < size:
        chunk = conn.recv(size - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


class _ClientConn:
    def __init__(self, sock, is_websocket):
        self.sock = sock
        self.is_websocket = is_websocket
        self.lock = threading.Lock()

    def send_json(self, obj):
        raw = json.dumps(obj, separators=(",", ":"))
        data = _encode_ws_text_frame(raw) if self.is_websocket else (raw + "\n").encode("utf-8")
        with self.lock:
            self.sock.sendall(data)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


class IPCBridge(UIAdapter):
    """Exposes HUD state updates and receives control/input commands over Unix socket or localhost WebSocket."""

    def __init__(
        self,
        transport="ws-ipc",
        host="127.0.0.1",
        port=8766,
        sock_path="/tmp/carthing-hid.sock",
        device_name="Car Thing HID",
        enabled_modes=None,
        button_cfg=None,
        evdev_enabled=True,
        ignore_back_btn=False,
        on_command=None,
    ):
        self.transport = transport  # "ws-ipc" | "sock"
        self.host = host
        self.port = int(port)
        self.sock_path = sock_path
        self.on_command = on_command or (lambda cmd: None)

        self.running = False
        self.server_sock = None
        self.bound_port = self.port
        self.clients = set()
        self.clients_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self._dirty_event = threading.Event()
        self._dirty = False
        self._immediate_dirty = False
        self._last_broadcast = 0.0
        self._touch_min_interval = 0.04  # ~25 FPS cap for high-frequency touch motion

        modes = list(enabled_modes) if enabled_modes else [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, MODE_KEYBOARD]
        self.state = {
            "type": "state",
            "version": APP_VERSION,
            "active": True,
            "evdev_enabled": bool(evdev_enabled),
            "ignore_back_btn": bool(ignore_back_btn),
            "mode": modes[0],
            "enabled_modes": modes,
            "button_cfg": button_cfg or {},
            "connected": False,
            "device_name": device_name,
            "host_mac": "",
            "host_name": "",
            "action_text": "",
            "touch_active": False,
            "touch_pos": None,
            "touch_pos2": None,
            "left_click": False,
            "btn_flash": None,
            "btn_held": None,
            "kbd_state": {
                "shift": False,
                "shift_locked": False,
                "symbols": False,
                "ctrl": False,
                "alt": False,
                "gui": False,
                "pressed": None,
            },
            "bt_devices": [],
        }
        self._kbd_keys = []

    def start(self):
        try:
            if self.transport == "sock":
                if not hasattr(socket, "AF_UNIX"):
                    raise RuntimeError("AF_UNIX sockets are not supported on this platform")
                if os.path.exists(self.sock_path):
                    try:
                        os.unlink(self.sock_path)
                    except OSError:
                        pass
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv.bind(self.sock_path)
                srv.listen(8)
                self.server_sock = srv
                self.running = True
                threading.Thread(target=self._broadcast_loop, daemon=True).start()
                threading.Thread(target=self._accept_loop, args=(False,), daemon=True).start()
                print(f"      • Local Unix socket IPC bridge active ({self.sock_path}).", flush=True)
            else:
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind((self.host, self.port))
                srv.listen(8)
                self.bound_port = srv.getsockname()[1]
                self.server_sock = srv
                self.running = True
                threading.Thread(target=self._broadcast_loop, daemon=True).start()
                threading.Thread(target=self._accept_loop, args=(True,), daemon=True).start()
                print(
                    f"      • Localhost WebSocket IPC bridge active (ws://{self.host}:{self.bound_port}).", flush=True
                )
            return True
        except Exception as e:
            print(f"      [!] IPC bridge start failed: {e}", flush=True)
            return False

    def snapshot_state(self, include_layout=False):
        with self.state_lock:
            snap = dict(self.state)
            snap["kbd_state"] = dict(self.state["kbd_state"])
            snap["bt_devices"] = list(self.state["bt_devices"])
            snap["enabled_modes"] = list(self.state["enabled_modes"])
            if include_layout and self._kbd_keys:
                snap["kbd_keys"] = list(self._kbd_keys)
            return snap

    def update_state(
        self,
        active=None,
        mode=None,
        enabled_modes=None,
        button_cfg=None,
        connected=None,
        device_name=None,
        host_mac=None,
        host_name=None,
        action=None,
        touch_pos=None,
        touch_pos2="_UNSET_",
        touch_active=None,
        left_click=False,
        btn_flash=None,
        btn_held="_UNSET_",
        kbd_keys=None,
        kbd_state=None,
        bt_devices=None,
    ):
        changed = False
        discrete_changed = False
        with self.state_lock:
            if kbd_keys is not None:
                self._kbd_keys = list(kbd_keys)
                changed = discrete_changed = True
            if active is not None and active != self.state["active"]:
                self.state["active"] = bool(active)
                changed = discrete_changed = True
            if mode is not None and mode != self.state["mode"]:
                self.state["mode"] = mode
                changed = discrete_changed = True
            if enabled_modes is not None:
                self.state["enabled_modes"] = list(enabled_modes)
                changed = discrete_changed = True
            if button_cfg is not None:
                self.state["button_cfg"] = button_cfg
                changed = discrete_changed = True
            if connected is not None and connected != self.state["connected"]:
                self.state["connected"] = bool(connected)
                changed = discrete_changed = True
            if device_name is not None and device_name != self.state["device_name"]:
                self.state["device_name"] = device_name
                changed = discrete_changed = True
            if host_mac is not None and host_mac != self.state["host_mac"]:
                self.state["host_mac"] = host_mac
                changed = discrete_changed = True
            if host_name is not None and host_name != self.state["host_name"]:
                self.state["host_name"] = host_name
                changed = discrete_changed = True
            if action is not None:
                self.state["action_text"] = action
                changed = discrete_changed = True
            if touch_active is not None and touch_active != self.state["touch_active"]:
                self.state["touch_active"] = bool(touch_active)
                if not touch_active:
                    self.state["touch_pos"] = None
                    self.state["touch_pos2"] = None
                changed = discrete_changed = True
            if touch_pos is not None:
                new_pos = list(touch_pos)
                if new_pos != self.state["touch_pos"]:
                    self.state["touch_pos"] = new_pos
                    changed = True
            if touch_pos2 != "_UNSET_":
                new_pos2 = list(touch_pos2) if touch_pos2 is not None else None
                if new_pos2 != self.state["touch_pos2"]:
                    if (new_pos2 is None) != (self.state["touch_pos2"] is None):
                        discrete_changed = True
                    self.state["touch_pos2"] = new_pos2
                    changed = True
            if left_click != self.state["left_click"]:
                self.state["left_click"] = bool(left_click)
                changed = discrete_changed = True
            if btn_flash is not None:
                self.state["btn_flash"] = btn_flash
                changed = discrete_changed = True
            elif self.state["btn_flash"] is not None:
                self.state["btn_flash"] = None
                changed = discrete_changed = True
            if btn_held != "_UNSET_" and btn_held != self.state["btn_held"]:
                self.state["btn_held"] = btn_held
                changed = discrete_changed = True
            if kbd_state is not None:
                self.state["kbd_state"].update(kbd_state)
                changed = discrete_changed = True
            if bt_devices is not None:
                self.state["bt_devices"] = list(bt_devices)
                changed = discrete_changed = True

            if changed:
                self._dirty = True
                if discrete_changed:
                    self._immediate_dirty = True

        if changed:
            self._dirty_event.set()

    def _broadcast_loop(self):
        """Asynchronous state broadcaster: instant for discrete events, ~25fps throttled for touch motion."""
        while self.running:
            self._dirty_event.wait(0.25)
            if not self.running:
                break
            self._dirty_event.clear()

            while self.running:
                with self.state_lock:
                    if not self._dirty:
                        break
                    immediate = self._immediate_dirty
                now = time.monotonic()
                if not immediate:
                    wait_s = self._touch_min_interval - (now - self._last_broadcast)
                    if wait_s > 0:
                        self._dirty_event.wait(wait_s)
                        self._dirty_event.clear()
                        continue
                with self.state_lock:
                    if not self._dirty:
                        break
                    self._dirty = False
                    self._immediate_dirty = False
                self._last_broadcast = time.monotonic()
                self.broadcast(self.snapshot_state())

    def broadcast(self, payload):
        with self.clients_lock:
            clients = list(self.clients)
        dead = []
        for client in clients:
            try:
                client.send_json(payload)
            except Exception:
                dead.append(client)
        if dead:
            with self.clients_lock:
                for client in dead:
                    self.clients.discard(client)
                    client.close()

    def _accept_loop(self, is_websocket):
        while self.running and self.server_sock:
            try:
                conn, _ = self.server_sock.accept()
            except OSError:
                break
            if is_websocket:
                try:
                    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
            threading.Thread(target=self._handle_client, args=(conn, is_websocket), daemon=True).start()

    def _perform_ws_handshake(self, conn):
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = conn.recv(4096)
            if not chunk:
                return False
            buf += chunk
            if len(buf) > 16384:
                return False
        header_text = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1", "ignore")
        ws_key = None
        for line in header_text.split("\r\n")[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip().lower() == "sec-websocket-key":
                    ws_key = v.strip()
                    break
        if not ws_key:
            return False
        accept = base64.b64encode(hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        conn.sendall(resp.encode("ascii"))
        return True

    def _read_ws_messages(self, client):
        conn = client.sock
        fragments = []
        while self.running:
            hdr = _recv_exact(conn, 2)
            if not hdr:
                break
            b0, b1 = hdr[0], hdr[1]
            fin = (b0 & 0x80) != 0
            opcode = b0 & 0x0F
            masked = (b1 & 0x80) != 0
            length = b1 & 0x7F
            if length == 126:
                ext = _recv_exact(conn, 2)
                if not ext:
                    break
                length = struct.unpack("!H", ext)[0]
            elif length == 127:
                ext = _recv_exact(conn, 8)
                if not ext:
                    break
                length = struct.unpack("!Q", ext)[0]
            if length > 1_048_576:
                break
            mask_key = _recv_exact(conn, 4) if masked else None
            if masked and not mask_key:
                break
            payload = _recv_exact(conn, length) if length > 0 else b""
            if payload is None:
                break
            if masked and payload:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

            if opcode == 0x8:  # Close
                try:
                    with client.lock:
                        conn.sendall(b"\x88\x00")
                except Exception:
                    pass
                break
            if opcode == 0x9:  # Ping -> Pong
                pong = bytes([0x8A, len(payload)]) + payload if len(payload) < 126 else b"\x8a\x00"
                with client.lock:
                    conn.sendall(pong)
                continue
            if opcode in (0x1, 0x0):
                fragments.append(payload)
                if fin:
                    raw = b"".join(fragments).decode("utf-8", "ignore")
                    fragments.clear()
                    yield raw

    def _read_line_messages(self, client):
        conn = client.sock
        buf = b""
        while self.running:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                text = line.decode("utf-8", "ignore").strip()
                if text:
                    yield text

    def _handle_client(self, conn, is_websocket):
        client = _ClientConn(conn, is_websocket)
        try:
            if is_websocket and not self._perform_ws_handshake(conn):
                client.close()
                return
            with self.clients_lock:
                self.clients.add(client)
            client.send_json(self.snapshot_state(include_layout=True))

            reader = self._read_ws_messages(client) if is_websocket else self._read_line_messages(client)
            for raw_msg in reader:
                try:
                    msg = json.loads(raw_msg)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict):
                    self.on_command(msg)
        except Exception:
            pass
        finally:
            with self.clients_lock:
                self.clients.discard(client)
            client.close()

    def close(self):
        self.running = False
        self._dirty_event.set()
        if self.server_sock:
            try:
                self.server_sock.close()
            except Exception:
                pass
            self.server_sock = None
        with self.clients_lock:
            clients = list(self.clients)
            self.clients.clear()
        for client in clients:
            client.close()
        if self.transport == "sock" and os.path.exists(self.sock_path):
            try:
                os.unlink(self.sock_path)
            except OSError:
                pass
