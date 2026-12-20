"""HUD view renderers for Trackpad (Vertical & Horizontal) and Horizontal Keyboard modes."""

import math

from .. import APP_VERSION
from ..config import MODE_SHORT_LABEL
from ..constants import MODE_KEYBOARD, MODE_VERTICAL_PAD
from .cairo_canvas import (
    COL_ACCENT_BG,
    COL_AMBER,
    COL_BG,
    COL_BLUE,
    COL_BLUE_CORE,
    COL_BORDER,
    COL_CYAN,
    COL_DOT,
    COL_GREEN,
    COL_GREEN_CORE,
    COL_KEY_BG,
    COL_MUTED,
    COL_PAD_BG,
    COL_PANEL,
    COL_RED,
    COL_RED_BG,
    COL_TEXT,
)


def _draw_bezel_buttons(canvas, labels, active_btn, blue_on_p1=False):
    for btn_id, bx_center, blbl in labels:
        if active_btn == btn_id:
            hl_col = COL_BLUE if (blue_on_p1 and btn_id == 1) else COL_CYAN
            pw = 44 if btn_id == 5 else 54
            canvas.rounded_rect(bx_center - pw / 2.0, 2, pw, 18, 4, hl_col)
            canvas.text(bx_center, 11, blbl, COL_BG, size=12.0, bold=True, align="center")
        else:
            canvas.text(bx_center, 11, blbl, COL_MUTED, size=12.0, bold=True, align="center")


def _next_mode_label(current_mode, enabled_modes):
    if not enabled_modes or len(enabled_modes) <= 1:
        return None
    idx = enabled_modes.index(current_mode) if current_mode in enabled_modes else 0
    nxt = enabled_modes[(idx + 1) % len(enabled_modes)]
    return MODE_SHORT_LABEL.get(nxt, nxt.upper())


def _btn_label(btn_cfg, key, default, use_shift=False):
    entry = btn_cfg.get(key, {}) if isinstance(btn_cfg, dict) else {}
    if use_shift and entry.get("shift_label"):
        return str(entry["shift_label"])[:6]
    return str(entry.get("label", default))[:6]


def render_keyboard_view(
    canvas,
    device_name,
    enabled_modes,
    btn_cfg,
    connected,
    host_name,
    action_text,
    kbd_keys,
    kbd_state,
    touch_pos,
    touch_active,
    active_btn=None,
):
    w, h = 800, 480
    canvas.fill_rect(0, 0, w, h, COL_BG)

    # Top Header Bar (0..44) with unified P1..P4 + corner 5th ESC positions matching Trackpad mode
    canvas.fill_rect(0, 0, w, 44, COL_PANEL)
    canvas.fill_rect(0, 42, w, 2, COL_BORDER)
    show_shift = kbd_state.get("shift", False)
    _draw_bezel_buttons(
        canvas,
        (
            (1, 100, _btn_label(btn_cfg, "preset1", "UNDO" if show_shift else "COPY", use_shift=show_shift)),
            (2, 290, _btn_label(btn_cfg, "preset2", "REDO" if show_shift else "PASTE", use_shift=show_shift)),
            (3, 480, _btn_label(btn_cfg, "preset3", "VOL-", use_shift=show_shift)),
            (4, 665, _btn_label(btn_cfg, "preset4", "VOL+", use_shift=show_shift)),
            (5, 776, _btn_label(btn_cfg, "side", "ESC", use_shift=show_shift)),
        ),
        active_btn,
    )

    dot_col = COL_GREEN if connected else COL_AMBER
    canvas.circle(20, 31, 5, dot_col)
    bt_label = (host_name if host_name else "BT Connected") if connected else f"Waiting • {device_name}"
    if len(bt_label) > 26:
        bt_label = bt_label[:25] + "…"
    canvas.text(33, 31, bt_label, COL_TEXT, size=14.0, bold=True)

    if action_text and connected:
        canvas.text(330, 31, action_text, COL_CYAN, size=14.0, bold=True)

    # Render all keycaps
    show_sym = kbd_state.get("symbols", False)
    shift_locked = kbd_state.get("shift_locked", False)
    pressed_idx = kbd_state.get("pressed", None)

    for idx, k in enumerate(kbd_keys):
        if k.get("footer_btn") or (k.get("only_connected") and not connected):
            continue
        kx, ky, kw, kh = k["rect"]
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

        canvas.rounded_rect(kx, ky, kw, kh, 8 if kh > 40 else 6, bg, border, 1.5)

        lbl = k["sym"] if (show_sym and k.get("sym")) else k["label"]
        if not show_sym and len(lbl) == 1 and lbl.isalpha():
            lbl = lbl.upper() if show_shift else lbl.lower()

        if len(lbl) == 1:
            font_sz = 22.0 if kh <= 40 else 28.0
        elif len(lbl) <= 3:
            font_sz = 18.0
        elif kh <= 36:
            font_sz = 13.5
        else:
            font_sz = 17.0

        canvas.text(kx + kw / 2.0, ky + kh / 2.0, lbl, fg, size=font_sz, bold=True, align="center")

    # Slim Bottom Legend Strip (442..480, 38px tall)
    canvas.fill_rect(0, 442, w, 38, COL_PANEL)
    canvas.fill_rect(0, 442, w, 2, COL_BORDER)
    if connected:
        for idx, k in enumerate(kbd_keys):
            if k.get("action") == "disconnect_bt":
                kx, ky, kw, kh = k["rect"]
                bg, border, fg = (COL_RED, COL_RED, COL_BG) if idx == pressed_idx else (COL_RED_BG, COL_RED, COL_RED)
                canvas.rounded_rect(kx, ky, kw, kh, 5, bg, border, 1.5)
                canvas.text(kx + kw / 2.0, ky + kh / 2.0, "Disconnect", fg, size=12.5, bold=True, align="center")

    if active_btn == 6:
        canvas.rounded_rect(175, 449, 230, 24, 5, COL_CYAN)
        canvas.text(290, 461, "Dial: ← / →  •  Press: Enter", COL_BG, size=13.5, bold=True, align="center")
    else:
        canvas.text(290, 461, "Dial: ← / →  •  Press: Enter", COL_MUTED, size=13.5, align="center")

    next_lbl = _next_mode_label(MODE_KEYBOARD, enabled_modes)
    if next_lbl:
        back_text = f"Back: {next_lbl.title()}"
        back_pressed = any(idx == pressed_idx and k.get("action") == "toggle_mode" for idx, k in enumerate(kbd_keys))
        if active_btn == 7 or back_pressed:
            canvas.rounded_rect(470, 449, 160, 24, 5, COL_GREEN if back_pressed else COL_CYAN)
            canvas.text(550, 461, back_text, COL_BG, size=13.5, bold=True, align="center")
        else:
            canvas.rounded_rect(470, 449, 160, 24, 5, COL_ACCENT_BG, COL_BORDER, 1.0)
            canvas.text(550, 461, back_text, COL_TEXT, size=13.5, align="center")

    canvas.text(w - 12, 462, APP_VERSION, COL_BORDER, size=11.0, align="right")

    if touch_active and touch_pos is not None:
        raw_x, raw_y = touch_pos
        tx = max(6, min(w - 6, raw_y))
        ty = max(6, min(h - 6, 479 - raw_x))
        canvas.circle(tx, ty, 5, COL_CYAN)


def render_trackpad_view(
    canvas,
    device_name,
    current_mode,
    enabled_modes,
    btn_cfg,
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
    vertical = current_mode == MODE_VERTICAL_PAD
    w, h = 480, 800
    canvas.fill_rect(0, 0, w, h, COL_BG)

    # Top Controls Strip (beside Dial & Back button)
    header_h = 46
    canvas.fill_rect(0, 0, w, header_h, COL_PANEL)
    canvas.fill_rect(0, header_h - 2, w, 2, COL_BORDER)

    if active_btn == 6:
        canvas.rounded_rect(56, 10, 186, 26, 6, COL_CYAN)
        canvas.text(149, 23, "DIAL: SCROLL / MID", COL_BG, size=13.0, bold=True, align="center")
    else:
        canvas.text(149, 23, "DIAL: SCROLL / MID", COL_MUTED, size=13.0, bold=True, align="center")

    next_lbl = _next_mode_label(current_mode, enabled_modes)
    if next_lbl:
        back_lbl = f"BACK: {next_lbl}"
        if active_btn == 7:
            canvas.rounded_rect(294, 10, 170, 26, 6, COL_CYAN)
            canvas.text(379, 23, back_lbl, COL_BG, size=13.0, bold=True, align="center")
        else:
            canvas.text(379, 23, back_lbl, COL_MUTED, size=13.0, bold=True, align="center")

    # Slim Bottom BT Status Bar (54px)
    footer_h = 54
    footer_y = h - footer_h
    canvas.fill_rect(0, footer_y, w, footer_h, COL_PANEL)
    canvas.fill_rect(0, footer_y, w, 2, COL_BORDER)

    dot_col = COL_GREEN if connected else COL_AMBER
    status_str = "BT Connected" if connected else "Waiting for BT"
    canvas.circle(22, footer_y + 18, 6, dot_col)
    canvas.text(36, footer_y + 18, status_str, COL_TEXT, size=16.0, bold=True)
    sub_ftr = (host_name if host_name else "Ready") if connected else device_name
    canvas.text(36, footer_y + 39, sub_ftr, COL_GREEN_CORE if connected else COL_AMBER, size=12.5, bold=True)

    if connected:
        canvas.rounded_rect(352, footer_y + 6, 114, 28, 6, COL_RED_BG, COL_RED, 1.5)
        canvas.text(409, footer_y + 20, "Disconnect", COL_RED, size=12.5, bold=True, align="center")
    canvas.text(w - 12, footer_y + 45, APP_VERSION, COL_BORDER, size=10.5, align="right")

    # Rotated Left-Bezel Button Labels (aligned with Keyboard mode)
    canvas.save()
    canvas.identity()
    _draw_bezel_buttons(
        canvas,
        (
            (5, 776, _btn_label(btn_cfg, "side", "ESC")),
            (4, 665, _btn_label(btn_cfg, "preset4", "VOL+")),
            (3, 480, _btn_label(btn_cfg, "preset3", "VOL-")),
            (2, 290, _btn_label(btn_cfg, "preset2", "RCLK")),
            (1, 100, _btn_label(btn_cfg, "preset1", "LCLK")),
        ),
        active_btn,
        blue_on_p1=True,
    )
    canvas.restore()

    # Trackpad Canvas
    pad_x = 28
    pad_y = header_h + 12
    pad_w = w - pad_x - 14
    pad_h = footer_y - pad_y - 12
    canvas.rounded_rect(pad_x, pad_y, pad_w, pad_h, 12, COL_PAD_BG, COL_GREEN if connected else COL_BORDER, 2.0)

    # Subtle dot grid
    for gy in range(pad_y + 32, pad_y + pad_h - 16, 48):
        for gx in range(pad_x + 32, pad_x + pad_w - 16, 48):
            canvas.circle(gx, gy, 1.8, COL_DOT)

    # Center watermark — rotates 90° inside the touch area when in Horizontal Trackpad mode
    if not touch_active and not left_click_flash and not action_text:
        cx = pad_x + pad_w / 2.0
        cy = pad_y + pad_h / 2.0
        canvas.save()
        if not vertical:
            canvas.translate(cx, cy)
            canvas.rotate(-math.pi / 2.0)
            cx, cy = 0.0, 0.0
        if connected:
            title = "Vertical Trackpad" if vertical else "Horizontal Trackpad"
            canvas.text(cx, cy - 38, title, COL_BORDER, size=26.0, bold=True, align="center")
            canvas.text(cx, cy + 2, "1-Finger: Move  •  Tap Click", COL_MUTED, size=15.0, align="center")
            canvas.text(cx, cy + 30, "2-Finger: Scroll  •  Tap Right-Click", COL_MUTED, size=15.0, align="center")
            canvas.text(cx, cy + 56, "2-Finger Pinch: Zoom", COL_MUTED, size=14.0, align="center")
        else:
            canvas.text(cx, cy - 18, device_name, COL_AMBER, size=30.0, bold=True, align="center")
            canvas.text(cx, cy + 20, "Pair in Settings → Bluetooth", COL_MUTED, size=16.0, align="center")
        canvas.restore()

    # Live touch point(s) mapped directly to physical screen under finger(s)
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
        canvas.circle(tx, ty, 24, ring_col)
        canvas.circle(tx, ty, 12, core_col)
        if touch_active and touch_pos2 is not None:
            rx2, ry2 = touch_pos2
            tx2 = max(pad_x + 22, min(pad_x + pad_w - 22, 479 - rx2))
            ty2 = max(pad_y + 22, min(pad_y + pad_h - 22, 799 - ry2))
            canvas.circle(tx2, ty2, 24, COL_CYAN)
            canvas.circle(tx2, ty2, 12, COL_TEXT)
    elif left_click_flash:
        canvas.circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 24, COL_BLUE)
        canvas.circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 12, COL_BLUE_CORE)
