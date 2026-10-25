#!/usr/bin/env python3
"""
Pure-Python Wayland SHM UI for Spotify Car Thing (Weston 800x480).
Zero external dependencies — talks directly to /run/wayland/wayland-0.
Supports both Vertical (Dial at Top, 480x800) and Horizontal (Landscape, 800x480) modes.
"""

import os
import mmap
import time
import array
import select
import socket
import struct
import threading

# Compact 5x7 uppercase/digit/symbol bitmap font (each char is 7 rows of 5-bit ints)
FONT_5X7 = {
    " ": (0, 0, 0, 0, 0, 0, 0),
    "A": (14, 17, 17, 31, 17, 17, 17),
    "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (14, 17, 16, 16, 16, 17, 14),
    "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31),
    "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 14),
    "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (14, 4, 4, 4, 4, 4, 14),
    "J": (7, 2, 2, 2, 18, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17),
    "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17),
    "N": (17, 25, 21, 19, 17, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13),
    "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (14, 17, 16, 14, 1, 17, 14),
    "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 27, 17),
    "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4),
    "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 19, 21, 25, 17, 14),
    "1": (4, 12, 4, 4, 4, 4, 14),
    "2": (14, 17, 1, 6, 8, 16, 31),
    "3": (30, 1, 1, 14, 1, 1, 30),
    "4": (2, 6, 10, 18, 31, 2, 2),
    "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (14, 16, 30, 17, 17, 17, 14),
    "7": (31, 1, 2, 4, 8, 8, 8),
    "8": (14, 17, 17, 14, 17, 17, 14),
    "9": (14, 17, 17, 15, 1, 1, 14),
    ":": (0, 4, 4, 0, 4, 4, 0),
    ".": (0, 0, 0, 0, 0, 12, 12),
    "-": (0, 0, 0, 31, 0, 0, 0),
    "+": (0, 4, 4, 31, 4, 4, 0),
    "/": (1, 2, 2, 4, 8, 8, 16),
    "|": (4, 4, 4, 4, 4, 4, 4),
    "(": (2, 4, 8, 8, 8, 4, 2),
    ")": (8, 4, 2, 2, 2, 4, 8),
    "[": (14, 8, 8, 8, 8, 8, 14),
    "]": (14, 2, 2, 2, 2, 2, 14),
    ">": (16, 8, 4, 2, 4, 8, 16),
    "<": (2, 4, 8, 16, 8, 4, 2),
    "!": (4, 4, 4, 4, 4, 0, 4),
    "%": (25, 25, 2, 4, 8, 19, 19),
    "_": (0, 0, 0, 0, 0, 0, 31),
}

# Colors (0x00RRGGBB in little-endian XRGB8888)
COL_BG          = 0x0D1117
COL_PANEL       = 0x161B22
COL_PAD_BG      = 0x11161E
COL_BORDER      = 0x263040
COL_DOT         = 0x222D3D
COL_TEXT        = 0xE6EDF3
COL_MUTED       = 0x8B949E
COL_GREEN       = 0x1DB954  # Spotify-inspired connected green
COL_AMBER       = 0xE3B341
COL_CYAN        = 0x39C5CF
COL_ACCENT_BG   = 0x1B2838
COL_TOUCH_RING  = 0x1DB954
COL_TOUCH_CORE  = 0x7EE787


class WaylandUI:
    """Renders an interactive trackpad & status HUD directly on Car Thing's Weston compositor."""

    BUF_W = 800
    BUF_H = 480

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

        # UI state
        self.mode = "vertical_dial_top"
        self.connected = False
        self.host_mac = ""
        self.action_text = ""
        self.action_until = 0.0
        self.touch_pos = None  # (raw_x, raw_y)
        self.touch_active = False
        self._dirty = True
        self._last_render = 0.0

        # Backing pixel array (800*480 uint32)
        self.pixels = array.array("I", [COL_BG] * (self.BUF_W * self.BUF_H))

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
            # wl_registry (id=2) global event (opcode=0)
            if obj_id == 2 and opcode == 0 and len(body) >= 12:
                name, slen = struct.unpack_from("<II", body, 0)
                iface = body[8 : 8 + slen - 1].decode("utf-8", "ignore")
                pad = (4 - (slen % 4)) % 4
                ver_off = 8 + slen + pad
                ver = struct.unpack_from("<I", body, ver_off)[0] if ver_off + 4 <= len(body) else 1
                self.globals[iface] = (name, ver)
            # wl_shell_surface ping (opcode=0) -> pong (opcode=0)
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
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(sock_path)

            # 1. Get registry (id=2) + sync callback (id=3)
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

            # 2. Bind wl_compositor, wl_shm, wl_shell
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

            # 3. Create surface & shell_surface (fullscreen)
            self.surface_id = self._alloc_id()
            self._send(comp_id, 0, struct.pack("<I", self.surface_id))

            self.shell_surface_id = self._alloc_id()
            self._send(shell_id, 0, struct.pack("<II", self.shell_surface_id, self.surface_id))
            # set_fullscreen(method=0, framerate=0, output=0)
            self._send(self.shell_surface_id, 5, struct.pack("<III", 0, 0, 0))

            # 4. Create SHM backing file in /tmp
            stride = self.BUF_W * 4
            shm_size = stride * self.BUF_H
            shm_path = "/tmp/hid_ui_shm.bin"
            self.shm_fd = os.open(shm_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
            os.ftruncate(self.shm_fd, shm_size)
            self.shm_mm = mmap.mmap(self.shm_fd, shm_size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

            pool_id = self._alloc_id()
            self._send(shm_id, 0, struct.pack("<Ii", pool_id, shm_size), fds=[self.shm_fd])

            self.buffer_id = self._alloc_id()
            # format=1 -> WL_SHM_FORMAT_XRGB8888
            self._send(
                pool_id, 0,
                struct.pack("<IiiiiI", self.buffer_id, 0, self.BUF_W, self.BUF_H, stride, 1)
            )

            self.ready = True
            self.render()
            threading.Thread(target=self._loop, daemon=True).start()
            print("      • Native Wayland HUD active (800x480 Weston SHM).", flush=True)
            return True
        except Exception as e:
            print(f"      [!] Wayland UI init failed: {e}", flush=True)
            return False

    def _loop(self):
        while self.running and self.ready:
            try:
                self._read_events(0.03)
                now = time.time()
                need_clear_action = self.action_text and now > self.action_until
                if need_clear_action:
                    self.action_text = ""
                    self._dirty = True
                if self._dirty and (now - self._last_render >= 0.033):  # ~30fps cap
                    self.render()
            except Exception:
                time.sleep(0.1)

    def update_state(self, mode=None, connected=None, host_mac=None, action=None, touch_pos=None, touch_active=None):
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
            if touch_active is not None and touch_active != self.touch_active:
                self.touch_active = touch_active
                if not touch_active:
                    self.touch_pos = None
                self._dirty = True
            if touch_pos is not None:
                self.touch_pos = touch_pos
                self._dirty = True

    # ---------------- Low-level drawing in logical orientation ----------------

    def _map_xy(self, x, y, vertical):
        if vertical:
            # Logical portrait 480x800 (Dial at Top, Buttons 1-4 on Left)
            # -> Weston 800x480 buffer: bx = 799 - y, by = x
            return 799 - y, x
        return x, y

    def _fill_rect(self, x, y, w, h, color, vertical):
        pix = self.pixels
        bw = self.BUF_W
        if vertical:
            # Clamp to 480x800
            x0 = max(0, x)
            y0 = max(0, y)
            x1 = min(480, x + w)
            y1 = min(800, y + h)
            if x0 >= x1 or y0 >= y1:
                return
            bx0 = 800 - y1
            bx1 = 800 - y0
            row_len = bx1 - bx0
            row_fill = array.array("I", [color] * row_len)
            for by in range(x0, x1):
                start = by * bw + bx0
                pix[start : start + row_len] = row_fill
        else:
            x0 = max(0, x)
            y0 = max(0, y)
            x1 = min(800, x + w)
            y1 = min(480, y + h)
            if x0 >= x1 or y0 >= y1:
                return
            row_len = x1 - x0
            row_fill = array.array("I", [color] * row_len)
            for by in range(y0, y1):
                start = by * bw + x0
                pix[start : start + row_len] = row_fill

    def _draw_border(self, x, y, w, h, color, thickness, vertical):
        self._fill_rect(x, y, w, thickness, color, vertical)
        self._fill_rect(x, y + h - thickness, w, thickness, color, vertical)
        self._fill_rect(x, y, thickness, h, color, vertical)
        self._fill_rect(x + w - thickness, y, thickness, h, color, vertical)

    def _draw_circle(self, cx, cy, r, color, vertical):
        r2 = r * r
        for dy in range(-r, r + 1):
            dx_max = int((r2 - dy * dy) ** 0.5)
            self._fill_rect(cx - dx_max, cy + dy, dx_max * 2 + 1, 1, color, vertical)

    def _draw_text(self, x, y, text, color, scale, vertical):
        cx = x
        for ch in text.upper():
            glyph = FONT_5X7.get(ch, FONT_5X7[" "])
            for row_idx, bits in enumerate(glyph):
                if bits:
                    for col_idx in range(5):
                        if bits & (1 << (4 - col_idx)):
                            self._fill_rect(cx + col_idx * scale, y + row_idx * scale, scale, scale, color, vertical)
            cx += 6 * scale

    def _text_width(self, text, scale):
        return max(0, len(text) * 6 * scale - scale)

    # ---------------- Full HUD Render ----------------

    def render(self):
        if not self.ready:
            return
        with self.lock:
            mode = self.mode
            connected = self.connected
            action_text = self.action_text
            touch_pos = self.touch_pos
            touch_active = self.touch_active
            self._dirty = False

        vertical = (mode == "vertical_dial_top")
        W = 480 if vertical else 800
        H = 800 if vertical else 480

        # Clear full buffer
        self._fill_rect(0, 0, W, H, COL_BG, vertical)

        # ---- Top Status Header ----
        header_h = 84 if vertical else 64
        self._fill_rect(0, 0, W, header_h, COL_PANEL, vertical)
        self._fill_rect(0, header_h - 2, W, 2, COL_BORDER, vertical)

        # Bluetooth status dot + text
        dot_col = COL_GREEN if connected else COL_AMBER
        status_str = "BT CONNECTED" if connected else "WAITING FOR BT"
        if vertical:
            self._draw_circle(28, 30, 8, dot_col, vertical)
            self._draw_text(48, 20, status_str, COL_TEXT, 3, vertical)
            self._draw_text(48, 54, "VERTICAL MODE  (DIAL TOP)", COL_MUTED, 2, vertical)
        else:
            self._draw_circle(28, 32, 8, dot_col, vertical)
            self._draw_text(48, 22, status_str, COL_TEXT, 3, vertical)
            mode_lbl = "HORIZONTAL MODE"
            mw = self._text_width(mode_lbl, 2)
            self._draw_text(W - mw - 20, 25, mode_lbl, COL_CYAN, 2, vertical)

        # ---- Bottom Controls Bar ----
        footer_h = 112 if vertical else 72
        footer_y = H - footer_h
        self._fill_rect(0, footer_y, W, footer_h, COL_PANEL, vertical)
        self._fill_rect(0, footer_y, W, 2, COL_BORDER, vertical)

        if vertical:
            # 2 rows of concise hardware key legends
            self._draw_text(20, footer_y + 18, "P1:L-CLK   P2:R-CLK", COL_TEXT, 2, vertical)
            self._draw_text(20, footer_y + 46, "P3:VOL-    P4:VOL+", COL_TEXT, 2, vertical)
            self._draw_text(20, footer_y + 76, "DIAL:SCROLL/MID  BACK:ROTATE", COL_MUTED, 2, vertical)
        else:
            self._draw_text(20, footer_y + 14, "P1:L-CLK   P2:R-CLK   P3:VOL-   P4:VOL+", COL_TEXT, 2, vertical)
            self._draw_text(20, footer_y + 42, "DIAL: SCROLL / MIDDLE CLICK    BACK: ROTATE", COL_MUTED, 2, vertical)

        # ---- Center Trackpad Canvas ----
        pad_m = 16
        pad_x = pad_m
        pad_y = header_h + pad_m
        pad_w = W - pad_m * 2
        pad_h = footer_y - pad_y - pad_m

        self._fill_rect(pad_x, pad_y, pad_w, pad_h, COL_PAD_BG, vertical)
        self._draw_border(pad_x, pad_y, pad_w, pad_h, COL_GREEN if connected else COL_BORDER, 2, vertical)

        # Subtle dot grid inside trackpad
        step = 48
        for gy in range(pad_y + 32, pad_y + pad_h - 16, step):
            for gx in range(pad_x + 32, pad_x + pad_w - 16, step):
                self._fill_rect(gx, gy, 3, 3, COL_DOT, vertical)

        # Center watermark hint
        if not touch_active and not action_text:
            hint = "TOUCHPAD" if connected else "PAIR CAR THING"
            hs = 3
            hw = self._text_width(hint, hs)
            self._draw_text(pad_x + (pad_w - hw) // 2, pad_y + pad_h // 2 - 22, hint, COL_BORDER, hs, vertical)
            sub = "SWIPE TO MOVE  TAP TO CLICK" if connected else "SETTINGS > BLUETOOTH"
            ss = 2
            sw = self._text_width(sub, ss)
            self._draw_text(pad_x + (pad_w - sw) // 2, pad_y + pad_h // 2 + 16, sub, COL_MUTED, ss, vertical)

        # Action feedback pill (clicks / scroll / volume / rotate)
        if action_text:
            sc = 3
            tw = self._text_width(action_text, sc)
            pill_w = min(pad_w - 24, tw + 36)
            pill_h = 48
            px = pad_x + (pad_w - pill_w) // 2
            py = pad_y + 24
            self._fill_rect(px, py, pill_w, pill_h, COL_ACCENT_BG, vertical)
            self._draw_border(px, py, pill_w, pill_h, COL_CYAN, 2, vertical)
            self._draw_text(px + (pill_w - tw) // 2, py + 14, action_text, COL_TEXT, sc, vertical)

        # Live touch finger indicator
        if touch_active and touch_pos is not None:
            raw_x, raw_y = touch_pos
            if vertical:
                tx = max(pad_x + 18, min(pad_x + pad_w - 18, 479 - raw_x))
                ty = max(pad_y + 18, min(pad_y + pad_h - 18, 799 - raw_y))
            else:
                tx = max(pad_x + 18, min(pad_x + pad_w - 18, raw_y))
                ty = max(pad_y + 18, min(pad_y + pad_h - 18, 479 - raw_x))
            self._draw_circle(tx, ty, 24, COL_TOUCH_RING, vertical)
            self._draw_circle(tx, ty, 12, COL_TOUCH_CORE, vertical)

        # Blit pixels to Wayland SHM and commit
        try:
            self.shm_mm.seek(0)
            self.shm_mm.write(self.pixels.tobytes())
            self._send(self.surface_id, 1, struct.pack("<Iii", self.buffer_id, 0, 0))
            self._send(self.surface_id, 2, struct.pack("<iiii", 0, 0, self.BUF_W, self.BUF_H))
            self._send(self.surface_id, 6)
            self._last_render = time.time()
        except Exception:
            pass

    def close(self):
        self.running = False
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
