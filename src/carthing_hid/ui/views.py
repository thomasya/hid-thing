"""Unified 800x480 HUD view renderers for Trackpad (V & H), Keyboard, and BT Device Picker."""

import math

from .. import APP_VERSION
from ..constants import MODE_HORIZONTAL_PAD, MODE_KEYBOARD, MODE_VERTICAL_PAD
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

_NEXT_MODE_COMPACT = {
    MODE_VERTICAL_PAD: "V-PAD",
    MODE_HORIZONTAL_PAD: "H-PAD",
    MODE_KEYBOARD: "KEYBD",
}


def _next_mode_compact(current_mode, enabled_modes):
    if not enabled_modes or len(enabled_modes) <= 1:
        return None
    idx = enabled_modes.index(current_mode) if current_mode in enabled_modes else 0
    nxt = enabled_modes[(idx + 1) % len(enabled_modes)]
    return _NEXT_MODE_COMPACT.get(nxt, nxt.upper()[:6])


def _btn_label(btn_cfg, key, default, use_shift=False):
    entry = btn_cfg.get(key, {}) if isinstance(btn_cfg, dict) else {}
    if use_shift and entry.get("shift_label"):
        return str(entry["shift_label"])[:6]
    return str(entry.get("label", default))[:6]


def _draw_bottom_bar(
    canvas,
    device_name,
    connected,
    host_name,
    bt_pressed=False,
    bt_active=False,
    show_bt_actions=False,
):
    """Shared bottom bar (y=440..480) used identically across Trackpad, Keyboard, and BT Menu.
    Status sits on the left; interactive BT Devices / Refresh / Done pills sit on the right
    (x=506..714) so they stay clear of DeskThing's bottom-left overlay button and the dial bezel.
    """
    w = 800
    canvas.fill_rect(0, 440, w, 40, COL_PANEL)
    canvas.fill_rect(0, 440, w, 2, COL_BORDER)

    dot_col = COL_GREEN if connected else COL_AMBER
    canvas.circle(22, 460, 5.5, dot_col)
    if connected:
        bt_text = f"BT Connected  •  {host_name}" if host_name else "BT Connected"
        bt_col = COL_GREEN_CORE
    else:
        bt_text = f"Waiting for BT  •  {device_name}"
        bt_col = COL_AMBER
    max_chars = 36 if show_bt_actions else 52
    if len(bt_text) > max_chars:
        bt_text = bt_text[: max_chars - 1] + "…"
    canvas.text(36, 460, bt_text, bt_col, size=13.5, bold=True)

    if show_bt_actions:
        canvas.rounded_rect(506, 448, 94, 24, 5, COL_KEY_BG, COL_BORDER, 1.5)
        canvas.text(553, 460, "Refresh", COL_TEXT, size=12.5, bold=True, align="center")

        canvas.rounded_rect(610, 448, 104, 24, 5, COL_ACCENT_BG, COL_BLUE, 1.5)
        canvas.text(662, 460, "Done", COL_BLUE_CORE, size=12.5, bold=True, align="center")
    else:
        bt_bg, bt_border, bt_fg = (
            (COL_BLUE, COL_BLUE_CORE, COL_TEXT)
            if (bt_pressed or bt_active)
            else (COL_ACCENT_BG, COL_BLUE, COL_BLUE_CORE)
        )
        canvas.rounded_rect(610, 448, 104, 24, 5, bt_bg, bt_border, 1.5)
        canvas.text(662, 460, "BT Devices", bt_fg, size=12.0, bold=True, align="center")

    canvas.text(w - 14, 460, APP_VERSION, COL_BORDER, size=11.0, align="right")


def _draw_unified_chrome(
    canvas,
    current_mode,
    enabled_modes,
    device_name,
    connected,
    host_name,
    top_labels,
    dial_label,
    active_btn=None,
    blue_on_p1=False,
    bt_pressed=False,
    back_pressed=False,
):
    """Draw identical 800x480 layout chrome across all 3 modes:
    - Top (y=0..24): hardware button functions (P1..P4 + ESC)
    - Right (x=752..800, y=24..440): Dial function + clickable Back/Next-Mode pill
    - Bottom (y=440..480): BT Devices button + BT status & host name + APP_VERSION
    """
    w = 800

    # ---- Top Bar (0..24): Physical Top Buttons ----
    canvas.fill_rect(0, 0, w, 24, COL_PANEL)
    canvas.fill_rect(0, 22, w, 2, COL_BORDER)
    for btn_id, bx_center, blbl in top_labels:
        if active_btn == btn_id:
            hl_col = COL_BLUE if (blue_on_p1 and btn_id == 1) else COL_CYAN
            pw = 44 if btn_id == 5 else 54
            canvas.rounded_rect(bx_center - pw / 2.0, 2, pw, 18, 4, hl_col)
            canvas.text(bx_center, 11, blbl, COL_BG, size=12.0, bold=True, align="center")
        else:
            canvas.text(bx_center, 11, blbl, COL_MUTED, size=12.0, bold=True, align="center")

    # ---- Right Bar (720..800, y=24..440): Physical Dial & Back Button ----
    # Positioned inward at cx=748 so labels stay completely clear of the physical dial bezel
    canvas.fill_rect(720, 24, 80, 416, COL_PANEL)
    canvas.fill_rect(720, 24, 2, 416, COL_BORDER)

    # Dial indicator (upper right, beside physical rotary dial)
    if active_btn == 6:
        canvas.rounded_rect(728, 34, 40, 240, 6, COL_CYAN)
        dial_col = COL_BG
    else:
        dial_col = COL_MUTED
    canvas.save()
    canvas.translate(748, 154)
    canvas.rotate(math.pi / 2.0)
    canvas.text(0, 0, dial_label, dial_col, size=12.5, bold=True, align="center")
    canvas.restore()

    # Clickable Back / Next-Mode pill (lower right, beside physical Back button)
    next_lbl = _next_mode_compact(current_mode, enabled_modes)
    if next_lbl:
        if back_pressed:
            bg, border, fg = COL_GREEN, COL_GREEN_CORE, COL_BG
        elif active_btn == 7:
            bg, border, fg = COL_CYAN, COL_CYAN, COL_BG
        else:
            bg, border, fg = COL_ACCENT_BG, COL_BORDER, COL_TEXT
        canvas.rounded_rect(728, 286, 40, 146, 6, bg, border, 1.2)
        canvas.save()
        canvas.translate(748, 359)
        canvas.rotate(math.pi / 2.0)
        canvas.text(0, 0, f"BACK: {next_lbl}", fg, size=12.0, bold=True, align="center")
        canvas.restore()

    # ---- Bottom Bar (440..480): Shared BT Devices + BT Status + Version ----
    _draw_bottom_bar(canvas, device_name, connected, host_name, bt_pressed=bt_pressed)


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

    show_sym = kbd_state.get("symbols", False)
    show_shift = kbd_state.get("shift", False)
    shift_locked = kbd_state.get("shift_locked", False)
    pressed_idx = kbd_state.get("pressed", None)

    bt_pressed = any(idx == pressed_idx and k.get("action") == "open_bt_menu" for idx, k in enumerate(kbd_keys))
    back_pressed = any(idx == pressed_idx and k.get("action") == "toggle_mode" for idx, k in enumerate(kbd_keys))

    _draw_unified_chrome(
        canvas,
        MODE_KEYBOARD,
        enabled_modes,
        device_name,
        connected,
        host_name,
        top_labels=(
            (1, 100, _btn_label(btn_cfg, "preset1", "UNDO" if show_shift else "COPY", use_shift=show_shift)),
            (2, 290, _btn_label(btn_cfg, "preset2", "REDO" if show_shift else "PASTE", use_shift=show_shift)),
            (3, 480, _btn_label(btn_cfg, "preset3", "VOL-", use_shift=show_shift)),
            (4, 665, _btn_label(btn_cfg, "preset4", "VOL+", use_shift=show_shift)),
            (5, 776, _btn_label(btn_cfg, "side", "ESC", use_shift=show_shift)),
        ),
        dial_label="DIAL: ←/→ • ENTER",
        active_btn=active_btn,
        bt_pressed=bt_pressed,
        back_pressed=back_pressed,
    )

    # Render all keycaps inside x=8..744, y=28..432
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
        elif is_toggled:
            bg, border, fg = COL_ACCENT_BG, COL_CYAN, COL_CYAN
        else:
            bg, border, fg = COL_KEY_BG, COL_BORDER, COL_TEXT

        canvas.rounded_rect(kx, ky, kw, kh, 8 if kh > 40 else 6, bg, border, 1.5)

        lbl = k["sym"] if (show_sym and k.get("sym")) else k["label"]
        if not show_sym and len(lbl) == 1 and lbl.isalpha():
            lbl = lbl.upper() if show_shift else lbl.lower()

        if len(lbl) == 1:
            font_sz = 22.0 if kh <= 46 else 27.0
        elif len(lbl) <= 3:
            font_sz = 17.5
        elif kh <= 36:
            font_sz = 13.5
        else:
            font_sz = 16.5

        canvas.text(kx + kw / 2.0, ky + kh / 2.0, lbl, fg, size=font_sz, bold=True, align="center")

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
    w, h = 800, 480
    vertical = current_mode == MODE_VERTICAL_PAD
    canvas.fill_rect(0, 0, w, h, COL_BG)

    _draw_unified_chrome(
        canvas,
        current_mode,
        enabled_modes,
        device_name,
        connected,
        host_name,
        top_labels=(
            (1, 100, _btn_label(btn_cfg, "preset1", "LCLK")),
            (2, 290, _btn_label(btn_cfg, "preset2", "RCLK")),
            (3, 480, _btn_label(btn_cfg, "preset3", "VOL-")),
            (4, 665, _btn_label(btn_cfg, "preset4", "VOL+")),
            (5, 776, _btn_label(btn_cfg, "side", "ESC")),
        ),
        dial_label="DIAL: SCROLL / MID",
        active_btn=active_btn,
        blue_on_p1=True,
    )

    # Trackpad Canvas inside x=10..712, y=32..432
    pad_x = 10
    pad_y = 32
    pad_w = 702
    pad_h = 400
    canvas.rounded_rect(pad_x, pad_y, pad_w, pad_h, 12, COL_PAD_BG, COL_GREEN if connected else COL_BORDER, 2.0)

    # Subtle dot grid
    for gy in range(pad_y + 32, pad_y + pad_h - 16, 48):
        for gx in range(pad_x + 32, pad_x + pad_w - 16, 48):
            canvas.circle(gx, gy, 1.8, COL_DOT)

    # Center watermark: rotated +90° in Vertical mode (reads upright when dial is at top), 0° in Horizontal mode
    if not touch_active and not left_click_flash and not action_text:
        cx = pad_x + pad_w / 2.0
        cy = pad_y + pad_h / 2.0
        canvas.save()
        if vertical:
            canvas.translate(cx, cy)
            canvas.rotate(math.pi / 2.0)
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

    # Live touch point(s) mapped directly in 800x480 landscape coordinates: tx=raw_y, ty=479-raw_x
    show_pos = touch_pos if touch_active else (last_touch_pos if left_click_flash else None)
    if show_pos is not None:
        raw_x, raw_y = show_pos
        tx = max(pad_x + 22, min(pad_x + pad_w - 22, raw_y))
        ty = max(pad_y + 22, min(pad_y + pad_h - 22, 479 - raw_x))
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
            tx2 = max(pad_x + 22, min(pad_x + pad_w - 22, ry2))
            ty2 = max(pad_y + 22, min(pad_y + pad_h - 22, 479 - rx2))
            canvas.circle(tx2, ty2, 24, COL_CYAN)
            canvas.circle(tx2, ty2, 12, COL_TEXT)
    elif left_click_flash:
        canvas.circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 24, COL_BLUE)
        canvas.circle(pad_x + pad_w / 2.0, pad_y + pad_h / 2.0, 12, COL_BLUE_CORE)


def render_bt_menu_view(
    canvas,
    device_name,
    connected,
    host_name,
    action_text,
    bt_devices,
    touch_pos,
    touch_active,
):
    """Render 800x480 Bluetooth Device Selection & Management page."""
    w, h = 800, 480
    canvas.fill_rect(0, 0, w, h, COL_BG)

    # Slim Top Header Bar (0..44)
    canvas.fill_rect(0, 0, w, 44, COL_PANEL)
    canvas.fill_rect(0, 42, w, 2, COL_BORDER)
    canvas.text(20, 22, "Bluetooth Devices", COL_TEXT, size=18.0, bold=True)
    hdr_note = action_text if action_text else f"Discoverable as {device_name}"
    canvas.text(
        w - 20, 22, hdr_note, COL_CYAN if action_text else COL_MUTED, size=13.0, bold=bool(action_text), align="right"
    )

    # Device Cards (up to 4 visible, y = 56..428)
    visible = (bt_devices or [])[:4]
    if not visible:
        canvas.rounded_rect(40, 150, 720, 160, 12, COL_PANEL, COL_BORDER, 1.5)
        canvas.text(400, 210, "No Paired Devices", COL_TEXT, size=24.0, bold=True, align="center")
        canvas.text(
            400,
            250,
            f"Pair '{device_name}' in your PC or Phone Bluetooth settings",
            COL_MUTED,
            size=15.0,
            align="center",
        )
    else:
        y = 56
        card_h = 84
        gap = 10
        for dev in visible:
            is_conn = dev.get("connected", False)
            is_phone = dev.get("is_phone", False)
            name = dev.get("name") or dev.get("mac", "Unknown")
            mac = dev.get("mac", "")
            if len(name) > 24:
                name = name[:23] + "…"

            border_col = COL_GREEN if is_conn else COL_BORDER
            canvas.rounded_rect(20, y, 760, card_h, 10, COL_PANEL, border_col, 2.0 if is_conn else 1.5)

            # Device type pill (PC / PHONE)
            badge_col = COL_CYAN if is_phone else COL_BLUE_CORE
            badge_lbl = "PHONE" if is_phone else "PC"
            canvas.rounded_rect(34, y + 26, 66, 32, 6, COL_ACCENT_BG, badge_col, 1.2)
            canvas.text(67, y + 42, badge_lbl, badge_col, size=12.0, bold=True, align="center")

            # Name & Status
            canvas.text(116, y + 30, name, COL_TEXT, size=19.0, bold=True)
            if is_conn:
                sub = f"{mac}  •  Connected"
                sub_col = COL_GREEN_CORE
            else:
                sub = f"{mac}  •  Paired"
                sub_col = COL_MUTED
            canvas.text(116, y + 56, sub, sub_col, size=12.5)

            # Connect / Disconnect button
            if is_conn:
                canvas.rounded_rect(532, y + 22, 126, 40, 7, COL_RED_BG, COL_RED, 1.5)
                canvas.text(595, y + 42, "Disconnect", COL_RED, size=14.0, bold=True, align="center")
            else:
                canvas.rounded_rect(532, y + 22, 126, 40, 7, COL_ACCENT_BG, COL_GREEN, 1.5)
                canvas.text(595, y + 42, "Connect", COL_GREEN_CORE, size=14.0, bold=True, align="center")

            # Forget button
            canvas.rounded_rect(670, y + 22, 94, 40, 7, COL_KEY_BG, COL_RED, 1.2)
            canvas.text(717, y + 42, "Forget", COL_RED, size=13.5, bold=True, align="center")

            y += card_h + gap

    # Shared Bottom Bar (440..480) with Refresh & Done buttons
    _draw_bottom_bar(canvas, device_name, connected, host_name, bt_active=True, show_bt_actions=True)

    if touch_active and touch_pos is not None:
        raw_x, raw_y = touch_pos
        tx = max(6, min(w - 6, raw_y))
        ty = max(6, min(h - 6, 479 - raw_x))
        canvas.circle(tx, ty, 6, COL_CYAN)
