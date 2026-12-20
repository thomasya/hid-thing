"""Color palette, ctypes libcairo.so.2 bindings, and vector drawing primitives."""

import ctypes
import math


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


class CairoCanvas:
    """Thin ctypes wrapper around /usr/lib/libcairo.so.2 for RGB24 off-screen rendering."""

    FONT_FAMILY = b"DejaVu Sans"

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.stride = width * 4
        self.shm_size = self.stride * height

        lib = ctypes.CDLL("/usr/lib/libcairo.so.2")
        self.lib = lib
        self._bind_functions(lib)

        self.buf = (ctypes.c_uint8 * self.shm_size)()
        self.surf = lib.cairo_image_surface_create_for_data(self.buf, CAIRO_FORMAT_RGB24, width, height, self.stride)
        self.cr = lib.cairo_create(self.surf)

    @staticmethod
    def _bind_functions(lib):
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

    def identity(self):
        self.lib.cairo_identity_matrix(self.cr)

    def save(self):
        self.lib.cairo_save(self.cr)

    def restore(self):
        self.lib.cairo_restore(self.cr)

    def translate(self, tx, ty):
        self.lib.cairo_translate(self.cr, float(tx), float(ty))

    def rotate(self, radians):
        self.lib.cairo_rotate(self.cr, float(radians))

    def flush(self):
        self.lib.cairo_surface_flush(self.surf)

    def fill_rect(self, x, y, w, h, color):
        c = self.lib
        c.cairo_set_source_rgb(self.cr, *color)
        c.cairo_rectangle(self.cr, float(x), float(y), float(w), float(h))
        c.cairo_fill(self.cr)

    def rounded_rect(self, x, y, w, h, r, fill_col, stroke_col=None, line_w=1.5):
        c = self.lib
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

    def circle(self, cx, cy, r, color):
        c = self.lib
        c.cairo_set_source_rgb(self.cr, *color)
        c.cairo_new_sub_path(self.cr)
        c.cairo_arc(self.cr, float(cx), float(cy), float(r), 0.0, 2.0 * math.pi)
        c.cairo_fill(self.cr)

    def text(self, x, y, text, color, size=18.0, bold=False, align="left"):
        c = self.lib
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

    def destroy(self):
        try:
            if self.cr:
                self.lib.cairo_destroy(self.cr)
            if self.surf:
                self.lib.cairo_surface_destroy(self.surf)
        except Exception:
            pass
