"""Wayland SHM client and background render loop for Car Thing's Weston compositor."""

import array
import mmap
import os
import select
import socket
import struct
import threading
import time

from ..constants import MODE_BT_MENU, MODE_HORIZONTAL_PAD, MODE_VERTICAL_PAD
from .base import UIAdapter
from .cairo_canvas import CairoCanvas
from .views import render_bt_menu_view, render_keyboard_view, render_trackpad_view


class WaylandUI(UIAdapter):
    """Manages Wayland SHM surface, thread-safe UI state, and 30fps dirty-frame rendering."""

    BUF_W = 800
    BUF_H = 480

    def __init__(self, runtime_dir="/run/wayland", device_name="Car Thing HID", enabled_modes=None, button_cfg=None):
        self.runtime_dir = runtime_dir
        self.sock = None
        self.shm_fd = None
        self.shm_mm = None
        self.next_id = 1
        self.globals = {}
        self.surface_id = 0
        self.shell_surface_id = 0
        self.buffer_id = 0
        self.ready = False
        self.running = True
        self.lock = threading.Lock()
        self.canvas = None

        # UI state
        self.enabled_modes = enabled_modes or [MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD, "horizontal"]
        self.button_cfg = button_cfg or {}
        self.mode = self.enabled_modes[0]
        self.connected = False
        self.device_name = device_name
        self.host_mac = ""
        self.host_name = ""
        self.action_text = ""
        self.action_until = 0.0
        self.touch_pos = None
        self.touch_pos2 = None
        self.last_touch_pos = None
        self.touch_active = False
        self.left_click_until = 0.0
        self.btn_flash = None
        self.btn_flash_until = 0.0
        self.btn_held = None
        self.bt_devices = []
        self.kbd_keys = []
        self.kbd_state = {
            "shift": False,
            "shift_locked": False,
            "symbols": False,
            "ctrl": False,
            "alt": False,
            "gui": False,
            "pressed": None,
        }
        self._dirty = True
        self._last_render = 0.0

    def _alloc_id(self):
        self.next_id += 1
        return self.next_id

    @staticmethod
    def _pack_str(s):
        b = s.encode("utf-8") + b"\x00"
        pad = (4 - (len(b) % 4)) % 4
        return struct.pack("<I", len(b)) + b + (b"\x00" * pad)

    def _send(self, obj_id, opcode, payload=b"", fds=None):
        size = 8 + len(payload)
        hdr = struct.pack("<II", obj_id, (size << 16) | (opcode & 0xFFFF))
        msg = hdr + payload
        if fds:
            self.sock.sendmsg([msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds).tobytes())])
        else:
            self.sock.sendall(msg)

    def _read_events(self, timeout=0.05):
        if not self.sock:
            return
        r, _, _ = select.select([self.sock], [], [], timeout)
        if not r:
            return
        try:
            data = self.sock.recv(16384)
        except Exception:
            return
        if not data:
            return
        off = 0
        while off + 8 <= len(data):
            obj_id, size_op = struct.unpack_from("<II", data, off)
            size = size_op >> 16
            opcode = size_op & 0xFFFF
            if size < 8 or off + size > len(data):
                break
            body = data[off + 8 : off + size]
            off += size
            if obj_id == 2 and opcode == 0 and len(body) >= 12:
                name, slen = struct.unpack_from("<II", body, 0)
                iface = body[8 : 8 + slen - 1].decode("utf-8", "ignore")
                pad = (4 - (slen % 4)) % 4
                ver_off = 8 + slen + pad
                ver = struct.unpack_from("<I", body, ver_off)[0] if ver_off + 4 <= len(body) else 1
                self.globals[iface] = (name, ver)
            elif obj_id == self.shell_surface_id and opcode == 0 and len(body) >= 4:
                serial = struct.unpack_from("<I", body, 0)[0]
                try:
                    self._send(self.shell_surface_id, 0, struct.pack("<I", serial))
                except Exception:
                    pass

    def start(self):
        sock_path = os.path.join(self.runtime_dir, "wayland-0")
        if not os.path.exists(sock_path):
            print(f"      [!] Wayland socket not found at {sock_path}; UI disabled.", flush=True)
            return False
        try:
            self.canvas = CairoCanvas(self.BUF_W, self.BUF_H)

            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(sock_path)

            reg_id = self._alloc_id()  # 2
            cb_id = self._alloc_id()  # 3
            self._send(1, 1, struct.pack("<I", reg_id))
            self._send(1, 0, struct.pack("<I", cb_id))

            deadline = time.time() + 1.5
            while time.time() < deadline:
                self._read_events(0.05)
                if "wl_compositor" in self.globals and "wl_shm" in self.globals and "wl_shell" in self.globals:
                    break

            if not ("wl_compositor" in self.globals and "wl_shm" in self.globals and "wl_shell" in self.globals):
                print("      [!] Required Wayland globals not found; UI disabled.", flush=True)
                return False

            comp_id = self._alloc_id()
            shm_id = self._alloc_id()
            shell_id = self._alloc_id()
            for iface, obj_id, req_ver in (
                ("wl_compositor", comp_id, 3),
                ("wl_shm", shm_id, 1),
                ("wl_shell", shell_id, 1),
            ):
                gname, gver = self.globals[iface]
                v = min(gver, req_ver)
                payload = struct.pack("<I", gname) + self._pack_str(iface) + struct.pack("<II", v, obj_id)
                self._send(reg_id, 0, payload)

            self.surface_id = self._alloc_id()
            self._send(comp_id, 0, struct.pack("<I", self.surface_id))

            self.shell_surface_id = self._alloc_id()
            self._send(shell_id, 0, struct.pack("<II", self.shell_surface_id, self.surface_id))
            self._send(self.shell_surface_id, 5, struct.pack("<III", 0, 0, 0))

            shm_size = self.canvas.shm_size
            self.shm_fd = os.open("/tmp/hid_ui_shm.bin", os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
            os.ftruncate(self.shm_fd, shm_size)
            self.shm_mm = mmap.mmap(self.shm_fd, shm_size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

            pool_id = self._alloc_id()
            self._send(shm_id, 0, struct.pack("<Ii", pool_id, shm_size), fds=[self.shm_fd])

            self.buffer_id = self._alloc_id()
            self._send(
                pool_id, 0, struct.pack("<IiiiiI", self.buffer_id, 0, self.BUF_W, self.BUF_H, self.canvas.stride, 1)
            )

            self.ready = True
            self.render()
            threading.Thread(target=self._loop, daemon=True).start()
            print("      • Native Wayland + Cairo HUD active (800x480 Weston SHM).", flush=True)
            return True
        except Exception as e:
            print(f"      [!] Wayland UI init failed: {e}", flush=True)
            return False

    def _loop(self):
        while self.running and self.ready:
            try:
                self._read_events(0.03)
                now = time.time()
                with self.lock:
                    if self.action_text and now > self.action_until:
                        self.action_text = ""
                        self._dirty = True
                    if self.left_click_until > 0 and now > self.left_click_until:
                        self.left_click_until = 0.0
                        self._dirty = True
                    if self.btn_flash is not None and now > self.btn_flash_until:
                        self.btn_flash = None
                        self._dirty = True
                if self._dirty and (now - self._last_render >= 0.033):
                    self.render()
            except Exception:
                time.sleep(0.1)

    def update_state(
        self,
        mode=None,
        connected=None,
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
        with self.lock:
            if mode is not None and mode != self.mode:
                self.mode = mode
                self._dirty = True
            if connected is not None and connected != self.connected:
                self.connected = connected
                self._dirty = True
            if host_mac is not None and host_mac != self.host_mac:
                self.host_mac = host_mac
                self._dirty = True
            if host_name is not None and host_name != self.host_name:
                self.host_name = host_name
                self._dirty = True
            if action is not None:
                self.action_text = action
                self.action_until = time.time() + 0.9
                self._dirty = True
            if left_click:
                self.left_click_until = time.time() + 0.25
                self._dirty = True
            if btn_flash is not None:
                self.btn_flash = btn_flash
                self.btn_flash_until = time.time() + 0.35
                self._dirty = True
            if btn_held != "_UNSET_":
                self.btn_held = btn_held
                self._dirty = True
            if touch_active is not None and touch_active != self.touch_active:
                self.touch_active = touch_active
                if not touch_active:
                    self.touch_pos = None
                    self.touch_pos2 = None
                self._dirty = True
            if touch_pos is not None:
                self.touch_pos = touch_pos
                self.last_touch_pos = touch_pos
                self._dirty = True
            if touch_pos2 != "_UNSET_":
                self.touch_pos2 = touch_pos2
                self._dirty = True
            if kbd_keys is not None:
                self.kbd_keys = kbd_keys
                self._dirty = True
            if kbd_state is not None:
                self.kbd_state.update(kbd_state)
                self._dirty = True
            if bt_devices is not None:
                self.bt_devices = list(bt_devices)
                self._dirty = True

    def render(self):
        if not self.ready:
            return
        now = time.time()
        with self.lock:
            mode = self.mode
            connected = self.connected
            host_name = self.host_name
            action_text = self.action_text
            touch_pos = self.touch_pos
            touch_pos2 = self.touch_pos2
            last_touch_pos = self.last_touch_pos
            touch_active = self.touch_active
            left_click_flash = (now < self.left_click_until) or (self.btn_held == 1)
            active_btn = (
                self.btn_held
                if self.btn_held is not None
                else (self.btn_flash if (self.btn_flash is not None and now < self.btn_flash_until) else None)
            )
            kbd_keys = list(self.kbd_keys)
            kbd_state = dict(self.kbd_state)
            bt_devices = list(self.bt_devices)
            self._dirty = False

        self.canvas.identity()
        if mode == MODE_BT_MENU:
            render_bt_menu_view(
                self.canvas,
                self.device_name,
                connected,
                host_name,
                action_text,
                bt_devices,
                touch_pos,
                touch_active,
            )
        elif mode in (MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD):
            render_trackpad_view(
                self.canvas,
                self.device_name,
                mode,
                self.enabled_modes,
                self.button_cfg.get("trackpad", {}),
                connected,
                host_name,
                action_text,
                touch_pos,
                touch_pos2,
                last_touch_pos,
                touch_active,
                left_click_flash,
                active_btn,
            )
        else:
            render_keyboard_view(
                self.canvas,
                self.device_name,
                self.enabled_modes,
                self.button_cfg.get("keyboard", {}),
                connected,
                host_name,
                action_text,
                kbd_keys,
                kbd_state,
                touch_pos,
                touch_active,
                active_btn,
            )

        self.canvas.flush()
        try:
            self.shm_mm.seek(0)
            self.shm_mm.write(self.canvas.buf)
            self._send(self.surface_id, 1, struct.pack("<Iii", self.buffer_id, 0, 0))
            self._send(self.surface_id, 2, struct.pack("<iiii", 0, 0, self.BUF_W, self.BUF_H))
            self._send(self.surface_id, 6)
            self._last_render = time.time()
        except Exception:
            pass

    def close(self):
        self.running = False
        if self.canvas:
            self.canvas.destroy()
        for closer in (
            lambda: self.shm_mm.close() if self.shm_mm else None,
            lambda: os.close(self.shm_fd) if self.shm_fd is not None else None,
            lambda: self.sock.close() if self.sock else None,
        ):
            try:
                closer()
            except Exception:
                pass
