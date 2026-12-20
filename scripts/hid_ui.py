#!/usr/bin/env python3
"""
Wayland SHM + Cairo TrueType UI for Spotify Car Thing (Weston 800x480).
Uses native /usr/lib/libcairo.so.2 via ctypes for crisp anti-aliased DejaVu Sans
typography, rounded keycaps, and smooth touch feedback with zero Python dependencies.
"""

import array
import ctypes
import math
import mmap
import os
import select
import socket
import struct
import threading
import time


# Colors as (R, G, B) floats 0.0..1.0
def _rgb(hex_val):
    return (
        ((hex_val >> 16) & 0xFF) / 255.0,
        ((hex_val >> 8) & 0xFF) / 255.0,
        (hex_val & 0xFF) / 255.0,
    )


COL_BG = _rgb(0x0D1117)
COL_PANEL = _rgb(0x161B22)
COL_PAD_BG = _rgb(0x11161E)
COL_KEY_BG = _rgb(0x1C2330)
COL_BORDER = _rgb(0x2D3748)
COL_DOT = _rgb(0x243042)
COL_TEXT = _rgb(0xF0F6FC)
COL_MUTED = _rgb(0x8B949E)
COL_GREEN = _rgb(0x1DB954)
COL_GREEN_CORE = _rgb(0x7EE787)
COL_BLUE = _rgb(0x2F81F7)
COL_BLUE_CORE = _rgb(0x79C0FF)
COL_AMBER = _rgb(0xE3B341)
COL_RED = _rgb(0xF85149)
COL_RED_BG = _rgb(0x301618)
COL_CYAN = _rgb(0x39C5CF)
COL_ACCENT_BG = _rgb(0x1B2838)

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
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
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
            ctypes.c_void_p,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.cairo_set_line_width.argtypes = [ctypes.c_void_p, ctypes.c_double]

        lib.cairo_new_sub_path.argtypes = [ctypes.c_void_p]
        lib.cairo_close_path.argtypes = [ctypes.c_void_p]
        lib.cairo_rectangle.argtypes = [
            ctypes.c_void_p,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.cairo_arc.argtypes = [
            ctypes.c_void_p,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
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
    APP_VERSION = "v0.0.1"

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
        self.host_name = ""
        self.action_text = ""
        self.action_until = 0.0
        self.touch_pos = None  # (raw_x, raw_y) finger 1
        self.touch_pos2 = None  # (raw_x, raw_y) finger 2
        self.last_touch_pos = None  # remembered for blue left-click flash
        self.touch_active = False
        self.left_click_until = 0.0
        self.btn_flash = None  # 1..7 for physical button highlight
        self.btn_flash_until = 0.0
        self.btn_held = None  # 1 or 2 while LCLK/RCLK is physically held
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

    def _pack_str(self, s):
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

            shm_path = "/tmp/hid_ui_shm.bin"
            self.shm_fd = os.open(shm_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
            os.ftruncate(self.shm_fd, shm_size)
            self.shm_mm = mmap.mmap(self.shm_fd, shm_size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

            pool_id = self._alloc_id()
            self._send(shm_id, 0, struct.pack("<Ii", pool_id, shm_size), fds=[self.shm_fd])

            self.buffer_id = self._alloc_id()
            self._send(pool_id, 0, struct.pack("<IiiiiI", self.buffer_id, 0, self.BUF_W, self.BUF_H, stride, 1))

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
            self._dirty = False

        c = self.cairo.lib
        c.cairo_identity_matrix(self.cr)
        if mode in ("vertical_dial_top", "horizontal_touchpad"):
            # Keep the exact Trackpad layout (buttons on bezel, dial/back at dial end, BT at far end)
            # and rotate only the center touch area instructions when in horizontal_touchpad mode
            c.cairo_translate(self.cr, 800.0, 0.0)
            c.cairo_rotate(self.cr, math.pi / 2.0)
            self._render_trackpad(
                480,
                800,
                mode == "vertical_dial_top",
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
            self._render_keyboard(
                800, 480, connected, host_name, action_text, kbd_keys, kbd_state, touch_pos, touch_active, active_btn
            )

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

    def _render_keyboard(
        self, W, H, connected, host_name, action_text, kbd_keys, kbd_state, touch_pos, touch_active, active_btn=None
    ):
        self._fill_rect(0, 0, W, H, COL_BG)

        # Top Header Bar (0..44) with unified P1..P4 + corner 5th ESC positions matching Trackpad mode
        self._fill_rect(0, 0, W, 44, COL_PANEL)
        self._fill_rect(0, 42, W, 2, COL_BORDER)
        show_shift = kbd_state.get("shift", False)
        p1_lbl = "UNDO" if show_shift else "COPY"
        p2_lbl = "REDO" if show_shift else "PASTE"
        for btn_id, bx_center, blbl in (
            (1, 100, p1_lbl),
            (2, 290, p2_lbl),
            (3, 480, "VOL-"),
            (4, 665, "VOL+"),
            (5, 776, "ESC"),
        ):
            if active_btn == btn_id:
                pw = 44 if btn_id == 5 else 54
                self._rounded_rect(bx_center - pw / 2.0, 2, pw, 18, 4, COL_CYAN)
                self._text(bx_center, 11, blbl, COL_BG, size=12.0, bold=True, align="center")
            else:
                self._text(bx_center, 11, blbl, COL_MUTED, size=12.0, bold=True, align="center")

        dot_col = COL_GREEN if connected else COL_AMBER
        self._circle(20, 31, 5, dot_col)
        bt_label = (host_name if host_name else "BT Connected") if connected else f"Waiting • {self.device_name}"
        if len(bt_label) > 26:
            bt_label = bt_label[:25] + "…"
        self._text(33, 31, bt_label, COL_TEXT, size=14.0, bold=True)

        if action_text and connected:
            self._text(330, 31, action_text, COL_CYAN, size=14.0, bold=True)

        # Render all keycaps with smooth DejaVu Sans
        show_sym = kbd_state.get("symbols", False)
        show_shift = kbd_state.get("shift", False)
        shift_locked = kbd_state.get("shift_locked", False)
        pressed_idx = kbd_state.get("pressed", None)

        for idx, k in enumerate(kbd_keys):
            if k.get("only_connected") and not connected:
                continue
            x, y, w, h = k["rect"]
            action = k.get("action")
            is_pressed = idx == pressed_idx
            is_toggled = (
                (action == "toggle_shift" and show_shift)
                or (action == "toggle_sym" and show_sym)
                or (action == "toggle_ctrl" and kbd_state.get("ctrl", False))
                or (action == "toggle_alt" and kbd_state.get("alt", False))
                or (action == "toggle_gui" and kbd_state.get("gui", False))
            )

            if is_pressed:
                bg, border, fg = COL_GREEN, COL_GREEN_CORE, COL_BG
            elif action == "toggle_shift" and shift_locked:
                bg, border, fg = COL_BLUE, COL_BLUE_CORE, COL_TEXT
            elif action == "disconnect_bt":
                bg, border, fg = COL_RED_BG, COL_RED, COL_RED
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
                font_sz = 22.0 if h <= 40 else 28.0
            elif len(lbl) <= 3:
                font_sz = 18.0
            elif h <= 36:
                font_sz = 13.5
            else:
                font_sz = 17.0

            self._text(x + w / 2.0, y + h / 2.0, lbl, fg, size=font_sz, bold=True, align="center")

        # Slim Bottom Legend Strip (442..480, 38px tall) + dial/back highlight + small version tag
        self._fill_rect(0, 442, W, 38, COL_PANEL)
        self._fill_rect(0, 442, W, 2, COL_BORDER)
        if connected:
            for idx, k in enumerate(kbd_keys):
                if k.get("action") == "disconnect_bt":
                    x, y, w, h = k["rect"]
                    bg, border, fg = (
                        (COL_RED, COL_RED, COL_BG) if idx == pressed_idx else (COL_RED_BG, COL_RED, COL_RED)
                    )
                    self._rounded_rect(x, y, w, h, 5, bg, border, 1.5)
                    self._text(x + w / 2.0, y + h / 2.0, "Disconnect", fg, size=12.5, bold=True, align="center")

        if active_btn == 6:
            self._rounded_rect(175, 449, 230, 24, 5, COL_CYAN)
            self._text(290, 461, "Dial: ← / →  •  Press: Enter", COL_BG, size=13.5, bold=True, align="center")
        else:
            self._text(290, 461, "Dial: ← / →  •  Press: Enter", COL_MUTED, size=13.5, align="center")

        if active_btn == 7:
            self._rounded_rect(470, 449, 160, 24, 5, COL_CYAN)
            self._text(550, 461, "Back: Trackpad", COL_BG, size=13.5, bold=True, align="center")
        else:
            self._text(550, 461, "Back: Trackpad", COL_MUTED, size=13.5, align="center")

        self._text(W - 12, 462, self.APP_VERSION, COL_BORDER, size=11.0, align="right")

        # Subtle live touch dot
        if touch_active and touch_pos is not None:
            raw_x, raw_y = touch_pos
            tx = max(6, min(W - 6, raw_y))
            ty = max(6, min(H - 6, 479 - raw_x))
            self._circle(tx, ty, 5, COL_CYAN)

    def _render_trackpad(
        self,
        W,
        H,
        vertical,
        connected,
        host_name,
        action_text,
        touch_pos,
        touch_pos2,
        last_touch_pos,
        touch_active,
        left_click_flash,
        active_btn=None,
    ):
        self._fill_rect(0, 0, W, H, COL_BG)

        # ---- Top Controls Strip (right beside Dial & Back button) ----
        header_h = 46
        self._fill_rect(0, 0, W, header_h, COL_PANEL)
        self._fill_rect(0, header_h - 2, W, 2, COL_BORDER)

        if active_btn == 6:
            self._rounded_rect(56, 10, 186, 26, 6, COL_CYAN)
            self._text(149, 23, "DIAL: SCROLL / MID", COL_BG, size=13.0, bold=True, align="center")
        else:
            self._text(149, 23, "DIAL: SCROLL / MID", COL_MUTED, size=13.0, bold=True, align="center")

        back_lbl = "BACK: H-TRACKPAD" if vertical else "BACK: KEYBOARD"
        if active_btn == 7:
            self._rounded_rect(294, 10, 170, 26, 6, COL_CYAN)
            self._text(379, 23, back_lbl, COL_BG, size=13.0, bold=True, align="center")
        else:
            self._text(379, 23, back_lbl, COL_MUTED, size=13.0, bold=True, align="center")

        # ---- Slim Bottom BT Status Bar (54px) ----
        footer_h = 54
        footer_y = H - footer_h
        self._fill_rect(0, footer_y, W, footer_h, COL_PANEL)
        self._fill_rect(0, footer_y, W, 2, COL_BORDER)

        dot_col = COL_GREEN if connected else COL_AMBER
        status_str = "BT Connected" if connected else "Waiting for BT"
        self._circle(22, footer_y + 18, 6, dot_col)
        self._text(36, footer_y + 18, status_str, COL_TEXT, size=16.0, bold=True)
        sub_ftr = (host_name if host_name else "Ready") if connected else f"{self.device_name}"
        self._text(36, footer_y + 39, sub_ftr, COL_GREEN_CORE if connected else COL_AMBER, size=12.5, bold=True)

        if connected:
            self._rounded_rect(352, footer_y + 6, 114, 28, 6, COL_RED_BG, COL_RED, 1.5)
            self._text(409, footer_y + 20, "Disconnect", COL_RED, size=12.5, bold=True, align="center")
        self._text(W - 12, footer_y + 45, self.APP_VERSION, COL_BORDER, size=10.5, align="right")

        # ---- Rotated Left-Bezel Button Labels (aligned with Keyboard mode) ----
        c = self.cairo.lib
        c.cairo_save(self.cr)
        c.cairo_identity_matrix(self.cr)
        for btn_id, bx_center, blbl in (
            (5, 776, "ESC"),
            (4, 665, "VOL+"),
            (3, 480, "VOL-"),
            (2, 290, "RCLK"),
            (1, 100, "LCLK"),
        ):
            if active_btn == btn_id:
                hl_col = COL_BLUE if btn_id == 1 else COL_CYAN
                pw = 44 if btn_id == 5 else 54
                self._rounded_rect(bx_center - pw / 2.0, 2, pw, 18, 4, hl_col)
                self._text(bx_center, 11, blbl, COL_BG, size=12.0, bold=True, align="center")
            else:
                self._text(bx_center, 11, blbl, COL_MUTED, size=12.0, bold=True, align="center")
        c.cairo_restore(self.cr)

        # ---- Trackpad Canvas ----
        pad_x = 28
        pad_y = header_h + 12
        pad_w = W - pad_x - 14
        pad_h = footer_y - pad_y - 12
        self._rounded_rect(pad_x, pad_y, pad_w, pad_h, 12, COL_PAD_BG, COL_GREEN if connected else COL_BORDER, 2.0)

        # Subtle dot grid
        step = 48
        for gy in range(pad_y + 32, pad_y + pad_h - 16, step):
            for gx in range(pad_x + 32, pad_x + pad_w - 16, step):
                self._circle(gx, gy, 1.8, COL_DOT)

        # Center watermark — rotates 90° inside the touch area when in Horizontal Trackpad mode!
        if not touch_active and not left_click_flash and not action_text:
            cx = pad_x + pad_w / 2.0
            cy = pad_y + pad_h / 2.0
            c.cairo_save(self.cr)
            if not vertical:
                c.cairo_translate(self.cr, cx, cy)
                c.cairo_rotate(self.cr, -math.pi / 2.0)
                cx, cy = 0.0, 0.0
            if connected:
                title = "Vertical Trackpad" if vertical else "Horizontal Trackpad"
                self._text(cx, cy - 38, title, COL_BORDER, size=26.0, bold=True, align="center")
                self._text(cx, cy + 2, "1-Finger: Move  •  Tap Click", COL_MUTED, size=15.0, align="center")
                self._text(cx, cy + 30, "2-Finger: Scroll  •  Tap Right-Click", COL_MUTED, size=15.0, align="center")
                self._text(cx, cy + 56, "2-Finger Pinch: Zoom", COL_MUTED, size=14.0, align="center")
            else:
                self._text(cx, cy - 18, self.device_name, COL_AMBER, size=30.0, bold=True, align="center")
                self._text(cx, cy + 20, "Pair in Settings → Bluetooth", COL_MUTED, size=16.0, align="center")
            c.cairo_restore(self.cr)

        # Live touch point(s): always mapped directly to physical screen under your finger(s)
        show_pos = touch_pos if touch_active else (last_touch_pos if left_click_flash else None)
        if show_pos is not None:
            raw_x, raw_y = show_pos
            tx = max(pad_x + 22, min(pad_x + pad_w - 22, 479 - raw_x))
            ty = max(pad_y + 22, min(pad_y + pad_h - 22, 799 - raw_y))
            if touch_active and touch_pos2 is not None:
                ring_col, core_col = COL_CYAN, COL_TEXT
            elif left_click_flash:
                ring_col, core_col = COL_BLUE, COL_BLUE_CORE
            else:
                ring_col, core_col = COL_GREEN, COL_GREEN_CORE
            self._circle(tx, ty, 24, ring_col)
            self._circle(tx, ty, 12, core_col)
            if touch_active and touch_pos2 is not None:
                rx2, ry2 = touch_pos2
                tx2 = max(pad_x + 22, min(pad_x + pad_w - 22, 479 - rx2))
                ty2 = max(pad_y + 22, min(pad_y + pad_h - 22, 799 - ry2))
                self._circle(tx2, ty2, 24, COL_CYAN)
                self._circle(tx2, ty2, 12, COL_TEXT)
        elif left_click_flash:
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
