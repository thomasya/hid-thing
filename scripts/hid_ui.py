#!/usr/bin/env python3
"""
Wayland SHM + Cairo TrueType UI for Spotify Car Thing (Weston 800x480).
Uses native /usr/lib/libcairo.so.2 via ctypes for crisp anti-aliased DejaVu Sans
typography, rounded keycaps, and smooth touch feedback with zero Python dependencies.
"""

import os
import math
import mmap
import time
import array
import ctypes
import select
import socket
import struct
import threading


# Colors as (R, G, B) floats 0.0..1.0
def _rgb(hex_val):
    return (
        ((hex_val >> 16) & 0xFF) / 255.0,
        ((hex_val >> 8) & 0xFF) / 255.0,
        (hex_val & 0xFF) / 255.0,
    )


COL_BG         = _rgb(0x0D1117)
COL_PANEL      = _rgb(0x161B22)
COL_PAD_BG     = _rgb(0x11161E)
COL_KEY_BG     = _rgb(0x1C2330)
COL_BORDER     = _rgb(0x2D3748)
COL_DOT        = _rgb(0x243042)
COL_TEXT       = _rgb(0xF0F6FC)
COL_MUTED      = _rgb(0x8B949E)
COL_GREEN      = _rgb(0x1DB954)
COL_GREEN_CORE = _rgb(0x7EE787)
COL_BLUE       = _rgb(0x2F81F7)
COL_BLUE_CORE  = _rgb(0x79C0FF)
COL_AMBER      = _rgb(0xE3B341)
COL_CYAN       = _rgb(0x39C5CF)
COL_ACCENT_BG  = _rgb(0x1B2838)

CAIRO_FORMAT_RGB24 = 1
CAIRO_FONT_SLANT_NORMAL = 0
CAIRO_FONT_WEIGHT_NORMAL = 0
CAIRO_FONT_WEIGHT_BOLD = 1


class _TextExtents(ctypes.Structure):
    _fields_ = [
        ("x_bearing", ctypes.c_double),
        ("y_bearing", ctypes.c_double),
        ("width", ctypes.c_double),
        ("height", ctypes.c_double),
        ("x_advance", ctypes.c_double),
        ("y_advance", ctypes.c_double),
    ]


class _CairoBindings:
    def __init__(self):
        lib = ctypes.CDLL("/usr/lib/libcairo.so.2")
        self.lib = lib

        lib.cairo_image_surface_create_for_data.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int
        ]
        lib.cairo_image_surface_create_for_data.restype = ctypes.c_void_p
        lib.cairo_surface_flush.argtypes = [ctypes.c_void_p]
        lib.cairo_surface_destroy.argtypes = [ctypes.c_void_p]

        lib.cairo_create.argtypes = [ctypes.c_void_p]
        lib.cairo_create.restype = ctypes.c_void_p
        lib.cairo_destroy.argtypes = [ctypes.c_void_p]

        lib.cairo_save.argtypes = [ctypes.c_void_p]
        lib.cairo_restore.argtypes = [ctypes.c_void_p]
        lib.cairo_identity_matrix.argtypes = [ctypes.c_void_p]
        lib.cairo_translate.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double]
        lib.cairo_rotate.argtypes = [ctypes.c_void_p, ctypes.c_double]

        lib.cairo_set_source_rgb.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double]
        lib.cairo_set_source_rgba.argtypes = [
            ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double
        ]
        lib.cairo_set_line_width.argtypes = [ctypes.c_void_p, ctypes.c_double]

        lib.cairo_new_sub_path.argtypes = [ctypes.c_void_p]
        lib.cairo_close_path.argtypes = [ctypes.c_void_p]
        lib.cairo_rectangle.argtypes = [
            ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double
        ]
        lib.cairo_arc.argtypes = [
            ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double
        ]
        lib.cairo_fill.argtypes = [ctypes.c_void_p]
        lib.cairo_fill_preserve.argtypes = [ctypes.c_void_p]
        lib.cairo_stroke.argtypes = [ctypes.c_void_p]

        lib.cairo_select_font_face.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
        lib.cairo_set_font_size.argtypes = [ctypes.c_void_p, ctypes.c_double]
        lib.cairo_move_to.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double]
        lib.cairo_show_text.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.cairo_text_extents.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(_TextExtents)]


class WaylandUI:
    """Renders a crisp Cairo-backed trackpad & keyboard HUD on Car Thing's Weston compositor."""

    BUF_W = 800
    BUF_H = 480
    FONT_FAMILY = b"DejaVu Sans"

    def __init__(self, runtime_dir="/run/wayland"):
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

        # Cairo surface & context backed by a ctypes byte buffer
        self.cairo = None
        self.c_buf = None
        self.c_surf = None
        self.cr = None

        # UI state
        self.mode = "vertical_dial_top"
        self.connected = False
        self.device_name = "Car Thing HID"
        self.host_mac = ""
        self.action_text = ""
        self.action_until = 0.0
        self.touch_pos = None       # (raw_x, raw_y)
        self.last_touch_pos = None  # remembered for blue left-click flash
        self.touch_active = False
        self.left_click_until = 0.0
        self.btn_flash = None       # 1..4 for physical Preset 1..4 highlight
        self.btn_flash_until = 0.0
        self.kbd_keys = []
        self.kbd_state = {
            "shift": False,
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

    def _pack_str(self, s):
        b = s.encode("utf-8") + b"\x00"
        pad = (4 - (len(b) % 4)) % 4
        return struct.pack("<I", len(b)) + b + (b"\x00" * pad)

    def _send(self, obj_id, opcode, payload=b"", fds=None):
        size = 8 + len(payload)
        hdr = struct.pack("<II", obj_id, (size << 16) | (opcode & 0xFFFF))
        msg = hdr + payload
        if fds:
            self.sock.sendmsg(
                [msg],
                [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds).tobytes())]
            )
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
            self.cairo = _CairoBindings()
            stride = self.BUF_W * 4
            shm_size = stride * self.BUF_H
            self.c_buf = (ctypes.c_uint8 * shm_size)()
            self.c_surf = self.cairo.lib.cairo_image_surface_create_for_data(
                self.c_buf, CAIRO_FORMAT_RGB24, self.BUF_W, self.BUF_H, stride
            )
            self.cr = self.cairo.lib.cairo_create(self.c_surf)

            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(sock_path)

            reg_id = self._alloc_id()  # 2
            cb_id = self._alloc_id()   # 3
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

            shm_path = "/tmp/hid_ui_shm.bin"
            self.shm_fd = os.open(shm_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
            os.ftruncate(self.shm_fd, shm_size)
            self.shm_mm = mmap.mmap(self.shm_fd, shm_size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

            pool_id = self._alloc_id()
            self._send(shm_id, 0, struct.pack("<Ii", pool_id, shm_size), fds=[self.shm_fd])

            self.buffer_id = self._alloc_id()
            self._send(
                pool_id, 0,
                struct.pack("<IiiiiI", self.buffer_id, 0, self.BUF_W, self.BUF_H, stride, 1)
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
        action=None,
        touch_pos=None,
        touch_active=None,
        left_click=False,
        btn_flash=None,
        kbd_keys=None,
        kbd_state=None,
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
            if touch_active is not None and touch_active != self.touch_active:
                self.touch_active = touch_active
                if not touch_active:
                    self.touch_pos = None
                self._dirty = True
            if touch_pos is not None:
                self.touch_pos = touch_pos
                self.last_touch_pos = touch_pos
                self._dirty = True
            if kbd_keys is not None:
                self.kbd_keys = kbd_keys
                self._dirty = True
            if kbd_state is not None:
                self.kbd_state.update(kbd_state)
                self._dirty = True

    # ---------------- Cairo Drawing Helpers ----------------

    def _fill_rect(self, x, y, w, h, color):
        c = self.cairo.lib
        c.cairo_set_source_rgb(self.cr, *color)
        c.cairo_rectangle(self.cr, float(x), float(y), float(w), float(h))
        c.cairo_fill(self.cr)

    def _rounded_rect(self, x, y, w, h, r, fill_col, stroke_col=None, line_w=1.5):
        c = self.cairo.lib
        x, y, w, h, r = float(x), float(y), float(w), float(h), float(r)
        c.cairo_new_sub_path(self.cr)
        c.cairo_arc(self.cr, x + w - r, y + r, r, -math.pi / 2, 0.0)
        c.cairo_arc(self.cr, x + w - r, y + h - r, r, 0.0, math.pi / 2)
        c.cairo_arc(self.cr, x + r, y + h - r, r, math.pi / 2, math.pi)
        c.cairo_arc(self.cr, x + r, y + r, r, math.pi, 3 * math.pi / 2)
        c.cairo_close_path(self.cr)
        if fill_col is not None:
            c.cairo_set_source_rgb(self.cr, *fill_col)
            if stroke_col is not None:
                c.cairo_fill_preserve(self.cr)
            else:
                c.cairo_fill(self.cr)
        if stroke_col is not None:
            c.cairo_set_source_rgb(self.cr, *stroke_col)
            c.cairo_set_line_width(self.cr, float(line_w))
            c.cairo_stroke(self.cr)

    def _circle(self, cx, cy, r, color):
        c = self.cairo.lib
        c.cairo_set_source_rgb(self.cr, *color)
        c.cairo_new_sub_path(self.cr)
        c.cairo_arc(self.cr, float(cx), float(cy), float(r), 0.0, 2.0 * math.pi)
        c.cairo_fill(self.cr)

    def _text(self, x, y, text, color, size=18.0, bold=False, align="left"):
        c = self.cairo.lib
        btext = text.encode("utf-8")
        weight = CAIRO_FONT_WEIGHT_BOLD if bold else CAIRO_FONT_WEIGHT_NORMAL
        c.cairo_select_font_face(self.cr, self.FONT_FAMILY, CAIRO_FONT_SLANT_NORMAL, weight)
        c.cairo_set_font_size(self.cr, float(size))
        ext = _TextExtents()
        c.cairo_text_extents(self.cr, btext, ctypes.byref(ext))
        tx = float(x)
        if align == "center":
            tx -= ext.width / 2.0 + ext.x_bearing
        elif align == "right":
            tx -= ext.width + ext.x_bearing
        ty = float(y) - (ext.y_bearing + ext.height / 2.0)
        c.cairo_set_source_rgb(self.cr, *color)
        c.cairo_move_to(self.cr, tx, ty)
        c.cairo_show_text(self.cr, btext)
        return ext.width

    # ---------------- Full HUD Render ----------------

    def render(self):
        if not self.ready:
            return
        now = time.time()
        with self.lock:
            mode = self.mode
            connected = self.connected
            action_text = self.action_text
            touch_pos = self.touch_pos
            last_touch_pos = self.last_touch_pos
            touch_active = self.touch_active
            left_click_flash = (now < self.left_click_until)
            active_btn = self.btn_flash if (self.btn_flash is not None and now < self.btn_flash_until) else None
            kbd_keys = list(self.kbd_keys)
            kbd_state = dict(self.kbd_state)
            self._dirty = False

        c = self.cairo.lib
        c.cairo_identity_matrix(self.cr)
        vertical = (mode == "vertical_dial_top")

        if vertical:
            # Map logical portrait (0..480, 0..800) onto Weston 800x480 buffer
            c.cairo_translate(self.cr, 800.0, 0.0)
            c.cairo_rotate(self.cr, math.pi / 2.0)
            self._render_trackpad(480, 800, connected, action_text, touch_pos, last_touch_pos, touch_active, left_click_flash, active_btn)
        else:
            self._render_keyboard(800, 480, connected, action_text, kbd_keys, kbd_state, touch_pos, touch_active, active_btn)

        c.cairo_surface_flush(self.c_surf)
        try:
            self.shm_mm.seek(0)
            self.shm_mm.write(self.c_buf)
            self._send(self.surface_id, 1, struct.pack("<Iii", self.buffer_id, 0, 0))
            self._send(self.surface_id, 2, struct.pack("<iiii", 0, 0, self.BUF_W, self.BUF_H))
            self._send(self.surface_id, 6)
            self._last_render = time.time()
        except Exception:
            pass

    def _render_keyboard(self, W, H, connected, action_text, kbd_keys, kbd_state, touch_pos, touch_active, active_btn=None):
        self._fill_rect(0, 0, W, H, COL_BG)

        # Top Header Bar (0..50) with small labels right under physical P1..P4
        self._fill_rect(0, 0, W, 50, COL_PANEL)
        self._fill_rect(0, 48, W, 2, COL_BORDER)
        for btn_id, bx_center, blbl in ((1, 94, "ESC"), (2, 290, "TAB"), (3, 487, "VOL-"), (4, 684, "VOL+")):
            if active_btn == btn_id:
                self._rounded_rect(bx_center - 24, 1, 48, 15, 4, COL_CYAN)
                self._text(bx_center, 8.5, blbl, COL_BG, size=11.0, bold=True, align="center")
            else:
                self._text(bx_center, 8.5, blbl, COL_MUTED, size=11.0, bold=True, align="center")

        dot_col = COL_GREEN if connected else COL_AMBER
        self._circle(22, 32, 6, dot_col)
        bt_label = "BT Connected" if connected else f"Waiting • {self.device_name}"
        self._text(36, 32, bt_label, COL_TEXT, size=16.0, bold=True)

        if action_text and connected:
            self._text(230, 32, action_text, COL_CYAN, size=15.0, bold=True)

        # Render all keycaps with smooth DejaVu Sans
        show_sym = kbd_state.get("symbols", False)
        show_shift = kbd_state.get("shift", False)
        pressed_idx = kbd_state.get("pressed", None)

        for idx, k in enumerate(kbd_keys):
            x, y, w, h = k["rect"]
            action = k.get("action")
            is_pressed = (idx == pressed_idx)
            is_toggled = (
                (action == "toggle_shift" and show_shift) or
                (action == "toggle_sym" and show_sym) or
                (action == "toggle_ctrl" and kbd_state.get("ctrl", False)) or
                (action == "toggle_alt" and kbd_state.get("alt", False)) or
                (action == "toggle_gui" and kbd_state.get("gui", False))
            )

            if is_pressed:
                bg, border, fg = COL_GREEN, COL_GREEN_CORE, COL_BG
            elif is_toggled:
                bg, border, fg = COL_ACCENT_BG, COL_CYAN, COL_CYAN
            elif action == "toggle_mode":
                bg, border, fg = COL_ACCENT_BG, COL_BORDER, COL_TEXT
            else:
                bg, border, fg = COL_KEY_BG, COL_BORDER, COL_TEXT

            self._rounded_rect(x, y, w, h, 8 if h > 40 else 6, bg, border, 1.5)

            lbl = k["sym"] if (show_sym and k.get("sym")) else k["label"]
            if not show_sym and len(lbl) == 1 and lbl.isalpha():
                lbl = lbl.upper() if show_shift else lbl.lower()

            if len(lbl) == 1:
                font_sz = 28.0
            elif len(lbl) <= 3:
                font_sz = 18.0
            elif h <= 36:
                font_sz = 14.0
            else:
                font_sz = 17.0

            self._text(x + w / 2.0, y + h / 2.0, lbl, fg, size=font_sz, bold=True, align="center")

        # Clean Bottom Legend Strip (418..480)
        self._fill_rect(0, 418, W, 62, COL_PANEL)
        self._fill_rect(0, 418, W, 2, COL_BORDER)
        self._text(W / 2.0, 449, "Dial: Left / Right   •   Press: Enter   •   Back: Trackpad", COL_MUTED, size=16.0, align="center")

        # Subtle live touch dot
        if touch_active and touch_pos is not None:
            raw_x, raw_y = touch_pos
            tx = max(6, min(W - 6, raw_y))
            ty = max(6, min(H - 6, 479 - raw_x))
            self._circle(tx, ty, 5, COL_CYAN)

    def _render_trackpad(self, W, H, connected, action_text, touch_pos, last_touch_pos, touch_active, left_click_flash, active_btn=None):
        self._fill_rect(0, 0, W, H, COL_BG)

        # Top Status Header
        header_h = 84
        self._fill_rect(0, 0, W, header_h, COL_PANEL)
        self._fill_rect(0, header_h - 2, W, 2, COL_BORDER)

        dot_col = COL_GREEN if connected else COL_AMBER
        status_str = "BT Connected" if connected else "Waiting for BT"
        tw = self._text(W - 18, 30, status_str, COL_TEXT, size=24.0, bold=True, align="right")
        self._circle(W - 18 - tw - 16, 30, 8, dot_col)
        sub_hdr = "Vertical Trackpad  •  Dial at Top" if connected else f"Bluetooth Name: {self.device_name}"
        self._text(W - 18, 60, sub_hdr, COL_MUTED if connected else COL_AMBER, size=14.0, bold=(not connected), align="right")

        # Bottom Controls Bar
        footer_h = 64
        footer_y = H - footer_h
        self._fill_rect(0, footer_y, W, footer_h, COL_PANEL)
        self._fill_rect(0, footer_y, W, 2, COL_BORDER)
        self._text(W / 2.0, footer_y + 32, "Dial: Scroll / Mid-Click   •   Back: Keyboard", COL_MUTED, size=15.0, align="center")

        # Rotated Left-Bezel Button Labels (aligned from header line to footer line)
        c = self.cairo.lib
        c.cairo_save(self.cr)
        c.cairo_identity_matrix(self.cr)
        for btn_id, vy_center, blbl in ((4, 115, "VOL+"), (3, 312, "VOL-"), (2, 509, "RCLK"), (1, 705, "LCLK")):
            bx = 799 - vy_center
            if active_btn == btn_id:
                hl_col = COL_BLUE if btn_id == 1 else COL_CYAN
                self._rounded_rect(bx - 28, 3, 56, 20, 5, hl_col)
                self._text(bx, 13, blbl, COL_BG, size=13.0, bold=True, align="center")
            else:
                self._text(bx, 13, blbl, COL_MUTED, size=13.0, bold=True, align="center")
        c.cairo_restore(self.cr)

        # Trackpad Canvas
        pad_x = 28
        pad_y = header_h + 14
        pad_w = W - pad_x - 14
        pad_h = footer_y - pad_y - 14
        self._rounded_rect(pad_x, pad_y, pad_w, pad_h, 12, COL_PAD_BG, COL_GREEN if connected else COL_BORDER, 2.0)

        # Subtle dot grid
        step = 48
        for gy in range(pad_y + 32, pad_y + pad_h - 16, step):
            for gx in range(pad_x + 32, pad_x + pad_w - 16, step):
                self._circle(gx, gy, 1.8, COL_DOT)

        # Center watermark when idle
        if not touch_active and not left_click_flash and not action_text:
            if connected:
                self._text(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0 - 14, "Trackpad", COL_BORDER, size=28.0, bold=True, align="center")
                self._text(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0 + 20, "Swipe to move  •  Tap to click", COL_MUTED, size=15.0, align="center")
            else:
                self._text(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0 - 18, self.device_name, COL_AMBER, size=30.0, bold=True, align="center")
                self._text(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0 + 20, "Pair in Settings → Bluetooth", COL_MUTED, size=16.0, align="center")

        # Action feedback pill (only for dial/mode actions, never for P1..P4 buttons)
        if action_text and action_text not in ("LEFT CLICK", "RIGHT CLICK", "VOL +", "VOL -"):
            pill_w = min(pad_w - 32, 220)
            pill_h = 44
            px = pad_x + (pad_w - pill_w) / 2.0
            py = pad_y + 24
            self._rounded_rect(px, py, pill_w, pill_h, 10, COL_ACCENT_BG, COL_CYAN, 1.5)
            self._text(px + pill_w / 2.0, py + pill_h / 2.0, action_text, COL_TEXT, size=18.0, bold=True, align="center")

        # Live touch point: Green while moving, Blue flash on Left Click!
        show_pos = touch_pos if touch_active else (last_touch_pos if left_click_flash else None)
        if show_pos is not None:
            raw_x, raw_y = show_pos
            tx = max(pad_x + 22, min(pad_x + pad_w - 22, 479 - raw_x))
            ty = max(pad_y + 22, min(pad_y + pad_h - 22, 799 - raw_y))
            ring_col = COL_BLUE if left_click_flash else COL_GREEN
            core_col = COL_BLUE_CORE if left_click_flash else COL_GREEN_CORE
            self._circle(tx, ty, 24, ring_col)
            self._circle(tx, ty, 12, core_col)
        elif left_click_flash:
            # Preset 1 clicked without touching the screen -> blue pulse at center
            self._circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 24, COL_BLUE)
            self._circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 12, COL_BLUE_CORE)

    def close(self):
        self.running = False
        try:
            if self.cr:
                self.cairo.lib.cairo_destroy(self.cr)
            if self.c_surf:
                self.cairo.lib.cairo_surface_destroy(self.c_surf)
        except Exception:
            pass
        try:
            if self.shm_mm:
                self.shm_mm.close()
        except Exception:
            pass
        try:
            if self.shm_fd is not None:
                os.close(self.shm_fd)
        except Exception:
            pass
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
