#include "include/llizard_plugin.h"
#include "ipc_client.h"

#include <ctype.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

/* ---------------- Unified Dark HUD Palette (matches views.py) ---------------- */

static const Color COL_BG         = {13, 17, 23, 255};
static const Color COL_PANEL      = {22, 27, 34, 255};
static const Color COL_PAD_BG     = {17, 22, 30, 255};
static const Color COL_KEY_BG     = {28, 35, 48, 255};
static const Color COL_BORDER     = {45, 55, 72, 255};
static const Color COL_DOT        = {36, 48, 66, 255};
static const Color COL_TEXT       = {240, 246, 252, 255};
static const Color COL_MUTED      = {139, 148, 158, 255};
static const Color COL_GREEN      = {29, 185, 84, 255};
static const Color COL_GREEN_CORE = {126, 231, 135, 255};
static const Color COL_BLUE       = {47, 129, 247, 255};
static const Color COL_BLUE_CORE  = {121, 192, 255, 255};
static const Color COL_AMBER      = {227, 179, 65, 255};
static const Color COL_RED        = {248, 81, 73, 255};
static const Color COL_RED_BG     = {48, 22, 24, 255};
static const Color COL_CYAN       = {57, 197, 207, 255};
static const Color COL_ACCENT_BG  = {27, 40, 56, 255};

/* ---------------- Plugin State ---------------- */

static HidIpcClient g_ipc;
static bool g_wants_close = false;
static int g_screen_w = 800;
static int g_screen_h = 480;

static bool g_prev_btn[7] = {false}; /* 1..5 hardware keys, 6 dial press */
static bool g_prev_touch = false;
static int g_last_touch_rx = -1;
static int g_last_touch_ry = -1;

static bool is_mode(const char *m) {
    return strcmp(g_ipc.state.mode, m) == 0;
}

static bool pt_in_rect(float px, float py, float x, float y, float w, float h) {
    return px >= x && px <= (x + w) && py >= y && py <= (y + h);
}

static void draw_text_centered(const char *text, int cx, int cy, int font_size, Color color) {
    if (!text || !text[0]) return;
    int tw = MeasureText(text, font_size);
    DrawText(text, cx - tw / 2, cy - font_size / 2, font_size, color);
}

/* ---------------- Chrome / Touch Hit-Testing ---------------- */

static bool handle_chrome_tap(float x, float y) {
    const HidState *st = &g_ipc.state;

    /* Bottom-bar BT Devices pill (x=12..118, y=448..472) */
    if (pt_in_rect(x, y, 8, 444, 114, 32)) {
        if (is_mode("bt_menu")) {
            hid_ipc_send_toggle_mode(&g_ipc);
        } else {
            hid_ipc_send_set_mode(&g_ipc, "bt_menu");
        }
        return true;
    }

    if (is_mode("bt_menu")) {
        /* Bottom-bar Refresh (560..646) and Done (654..732) */
        if (pt_in_rect(x, y, 560, 444, 86, 32)) {
            hid_ipc_send_bt_list(&g_ipc);
            return true;
        }
        if (pt_in_rect(x, y, 654, 444, 80, 32)) {
            hid_ipc_send_toggle_mode(&g_ipc);
            return true;
        }

        /* Device card Connect/Disconnect & Forget buttons */
        for (int i = 0; i < st->bt_device_count && i < HID_MAX_BT_DEVICES; i++) {
            float cy = 56.0f + (float)i * 94.0f;
            if (pt_in_rect(x, y, 536.0f, cy + 22.0f, 126.0f, 40.0f)) {
                if (st->bt_devices[i].connected) {
                    hid_ipc_send_bt_disconnect(&g_ipc);
                } else {
                    hid_ipc_send_bt_connect(&g_ipc, st->bt_devices[i].mac);
                }
                return true;
            }
            if (pt_in_rect(x, y, 672.0f, cy + 22.0f, 92.0f, 40.0f)) {
                hid_ipc_send_bt_forget(&g_ipc, st->bt_devices[i].mac);
                return true;
            }
        }
        return true;
    }

    /* Right-bar BACK pill (x=726..792, y=286..432) */
    if (pt_in_rect(x, y, 720.0f, 280.0f, 80.0f, 156.0f)) {
        hid_ipc_send_toggle_mode(&g_ipc);
        return true;
    }

    return false;
}

/* ---------------- Lifecycle Callbacks ---------------- */

static void hid_init(int screenWidth, int screenHeight) {
    g_screen_w = screenWidth > 0 ? screenWidth : 800;
    g_screen_h = screenHeight > 0 ? screenHeight : 480;
    g_wants_close = false;
    memset(g_prev_btn, 0, sizeof(g_prev_btn));
    g_prev_touch = false;
    g_last_touch_rx = -1;
    g_last_touch_ry = -1;

    hid_ipc_init(&g_ipc, NULL);
    if (g_ipc.state.ipc_connected) {
        hid_ipc_send_resume(&g_ipc);
    }
}

static void hid_update(const LlzInputState *input, float deltaTime) {
    hid_ipc_poll(&g_ipc, deltaTime);
    if (!input) return;

    /* Back button: hold exits back to llizardOS launcher and pauses HID capture */
    if (input->backHold) {
        hid_ipc_send_pause(&g_ipc);
        g_wants_close = true;
        return;
    }

    /*
     * On Car Thing hardware (evdev_enabled == true), run_hid.py polls /dev/input/event*
     * directly at 200Hz while active (giving full 2-finger scroll/pinch/right-click and
     * hold-to-drag LCLK). Only forward LlzInputState events over IPC when --no-evdev is used.
     */
    if (g_ipc.state.evdev_enabled) {
        return;
    }

    if (input->backClick) {
        hid_ipc_send_toggle_mode(&g_ipc);
    }

    /* Hardware preset buttons (1..5) and dial press (6) forwarded on state edge */
    bool cur_btn[7] = {
        false,
        input->button1Down,
        input->button2Down,
        input->button3Down,
        input->button4Down,
        input->button5Down,
        input->selectDown,
    };
    for (int id = 1; id <= 6; id++) {
        if (cur_btn[id] != g_prev_btn[id]) {
            g_prev_btn[id] = cur_btn[id];
            hid_ipc_send_input_button(&g_ipc, id, cur_btn[id]);
        }
    }

    /* Rotary dial scroll */
    if (fabsf(input->scrollDelta) >= 0.5f) {
        int steps = (int)(input->scrollDelta > 0 ? ceilf(input->scrollDelta) : floorf(input->scrollDelta));
        if (steps != 0) {
            hid_ipc_send_input_dial(&g_ipc, steps);
        }
    }

    /* Touchscreen / pointer input */
    float px = input->mousePos.x;
    float py = input->mousePos.y;

    if (input->mouseJustPressed) {
        if (handle_chrome_tap(px, py)) {
            g_prev_touch = false;
            return;
        }
    }

    if (is_mode("bt_menu")) {
        return;
    }

    if (input->mousePressed) {
        int raw_x = 479 - (int)py;
        int raw_y = (int)px;
        if (raw_x < 0) raw_x = 0;
        if (raw_x > 479) raw_x = 479;
        if (raw_y < 0) raw_y = 0;
        if (raw_y > 799) raw_y = 799;

        if (!g_prev_touch || raw_x != g_last_touch_rx || raw_y != g_last_touch_ry) {
            hid_ipc_send_input_touch(&g_ipc, raw_x, raw_y, true, 0);
            g_last_touch_rx = raw_x;
            g_last_touch_ry = raw_y;
            g_prev_touch = true;
        }
    } else if (g_prev_touch) {
        hid_ipc_send_input_touch(&g_ipc, g_last_touch_rx, g_last_touch_ry, false, 0);
        g_prev_touch = false;
    }
}

/* ---------------- Raylib HUD Rendering (800x480) ---------------- */

static void draw_top_bar(const HidState *st) {
    bool is_kbd = is_mode("horizontal");
    bool shift = st->kbd.shift;

    DrawRectangle(0, 0, g_screen_w, 24, COL_PANEL);
    DrawLine(0, 24, g_screen_w, 24, COL_BORDER);

    const char *labels[5];
    if (is_kbd) {
        labels[0] = shift ? "UNDO" : "COPY";
        labels[1] = shift ? "REDO" : "PASTE";
        labels[2] = "VOL-";
        labels[3] = "VOL+";
        labels[4] = "ESC";
    } else {
        labels[0] = "LCLK";
        labels[1] = "RCLK";
        labels[2] = "VOL-";
        labels[3] = "VOL+";
        labels[4] = "ESC";
    }

    int centers[5] = {100, 290, 480, 665, 774};
    int active_btn = (st->btn_held >= 0) ? st->btn_held : st->btn_flash;

    for (int i = 0; i < 5; i++) {
        int id = i + 1;
        bool active = (active_btn == id);
        int w = (id == 5) ? 44 : 54;
        Rectangle r = {(float)(centers[i] - w / 2), 3.0f, (float)w, 18.0f};
        if (active) {
            Color bg = (!is_kbd && id == 1) ? COL_BLUE : COL_CYAN;
            DrawRectangleRounded(r, 0.25f, 4, bg);
            draw_text_centered(labels[i], centers[i], 12, 12, COL_BG);
        } else {
            draw_text_centered(labels[i], centers[i], 12, 12, COL_MUTED);
        }
    }
}

static void draw_right_bar(const HidState *st) {
    bool is_kbd = is_mode("horizontal");
    int active_btn = (st->btn_held >= 0) ? st->btn_held : st->btn_flash;

    DrawRectangle(720, 24, 80, 416, COL_PANEL);
    DrawLine(720, 24, 720, 440, COL_BORDER);

    /* Dial indicator */
    Rectangle dial_r = {726.0f, 34.0f, 68.0f, 236.0f};
    if (active_btn == 6) {
        DrawRectangleRounded(dial_r, 0.15f, 4, COL_CYAN);
        draw_text_centered("DIAL", 760, 134, 13, COL_BG);
        draw_text_centered(is_kbd ? "L/R" : "SCRL", 760, 154, 12, COL_BG);
        draw_text_centered(is_kbd ? "ENTER" : "MID", 760, 172, 12, COL_BG);
    } else {
        draw_text_centered("DIAL", 760, 134, 13, COL_MUTED);
        draw_text_centered(is_kbd ? "L/R" : "SCRL", 760, 154, 12, COL_MUTED);
        draw_text_centered(is_kbd ? "ENTER" : "MID", 760, 172, 12, COL_MUTED);
    }

    /* BACK mode cycle pill (short=mode, hold=exit) */
    Rectangle back_r = {726.0f, 286.0f, 68.0f, 146.0f};
    bool back_active = (active_btn == 7);
    DrawRectangleRounded(back_r, 0.15f, 4, back_active ? COL_CYAN : COL_ACCENT_BG);
    DrawRectangleRoundedLinesEx(back_r, 0.15f, 4, 1.5f, back_active ? COL_CYAN : COL_BORDER);

    const char *next_lbl = "MODE";
    if (is_mode("vertical_dial_top")) next_lbl = "H-PAD";
    else if (is_mode("horizontal_touchpad")) next_lbl = "KEYBD";
    else if (is_mode("horizontal")) next_lbl = "V-PAD";

    Color tc = back_active ? COL_BG : COL_TEXT;
    draw_text_centered("BACK", 760, 338, 13, tc);
    draw_text_centered(next_lbl, 760, 358, 12, tc);
    draw_text_centered("HOLD:EXIT", 760, 384, 10, back_active ? COL_BG : COL_MUTED);
}

static void draw_bottom_bar(const HidState *st) {
    DrawRectangle(0, 440, g_screen_w, 40, COL_PANEL);
    DrawLine(0, 440, g_screen_w, 440, COL_BORDER);

    /* BT Devices pill */
    bool in_bt = is_mode("bt_menu");
    Rectangle bt_r = {12.0f, 448.0f, 104.0f, 24.0f};
    DrawRectangleRounded(bt_r, 0.25f, 4, in_bt ? COL_BLUE : COL_ACCENT_BG);
    DrawRectangleRoundedLinesEx(bt_r, 0.25f, 4, 1.5f, in_bt ? COL_BLUE_CORE : COL_BLUE);
    draw_text_centered("BT Devices", 64, 460, 13, in_bt ? COL_TEXT : COL_BLUE_CORE);

    /* Status dot & text */
    DrawCircle(132, 460, 5.5f, st->connected ? COL_GREEN : COL_AMBER);
    char status[96];
    if (!st->ipc_connected) {
        snprintf(status, sizeof(status), "Connecting to Car Thing HID daemon...");
    } else if (st->connected) {
        if (st->host_name[0]) snprintf(status, sizeof(status), "BT Connected - %s", st->host_name);
        else snprintf(status, sizeof(status), "BT Connected");
    } else {
        snprintf(status, sizeof(status), "Waiting for BT - %s", st->device_name);
    }
    DrawText(status, 146, 453, 14, st->connected ? COL_GREEN_CORE : COL_AMBER);

    if (in_bt) {
        Rectangle ref_r = {564.0f, 448.0f, 82.0f, 24.0f};
        Rectangle done_r = {656.0f, 448.0f, 74.0f, 24.0f};
        DrawRectangleRounded(ref_r, 0.25f, 4, COL_KEY_BG);
        DrawRectangleRoundedLinesEx(ref_r, 0.25f, 4, 1.5f, COL_BORDER);
        draw_text_centered("Refresh", 605, 460, 12, COL_TEXT);

        DrawRectangleRounded(done_r, 0.25f, 4, COL_KEY_BG);
        DrawRectangleRoundedLinesEx(done_r, 0.25f, 4, 1.5f, COL_BORDER);
        draw_text_centered("Done", 693, 460, 12, COL_TEXT);
    }

    int vw = MeasureText(st->version, 12);
    DrawText(st->version, g_screen_w - vw - 12, 454, 12, COL_BORDER);
}

static void draw_trackpad(const HidState *st) {
    Rectangle pad = {10.0f, 32.0f, 702.0f, 400.0f};
    DrawRectangleRounded(pad, 0.04f, 6, COL_PAD_BG);
    DrawRectangleRoundedLinesEx(pad, 0.04f, 6, 2.0f, st->connected ? COL_GREEN : COL_BORDER);

    /* Subtle dot grid */
    for (int gx = 34; gx < 700; gx += 48) {
        for (int gy = 56; gy < 424; gy += 48) {
            DrawCircle(gx, gy, 1.8f, COL_DOT);
        }
    }

    if (!st->touch_active && !st->left_click) {
        if (st->connected) {
            bool vertical = is_mode("vertical_dial_top");
            draw_text_centered(vertical ? "Vertical Trackpad" : "Horizontal Trackpad", 361, 196, 26, COL_BORDER);
            draw_text_centered("1-Finger: Move  |  Tap: Click", 361, 232, 15, COL_MUTED);
            draw_text_centered("2-Finger: Scroll  |  Tap: Right-Click", 361, 254, 14, COL_MUTED);
            draw_text_centered("2-Finger Pinch: Zoom", 361, 276, 14, COL_MUTED);
        } else {
            draw_text_centered(st->device_name, 361, 210, 28, COL_AMBER);
            draw_text_centered("Pair in Settings -> Bluetooth", 361, 248, 16, COL_MUTED);
        }
    }

    bool multi = st->touch_active && st->has_touch_pos2;
    if (st->touch_active && st->has_touch_pos) {
        int tx = st->touch_y;
        int ty = 479 - st->touch_x;
        if (tx < 34) tx = 34;
        if (tx > 688) tx = 688;
        if (ty < 56) ty = 56;
        if (ty > 408) ty = 408;

        Color outer = multi ? COL_CYAN : (st->left_click ? COL_BLUE : COL_GREEN);
        Color inner = multi ? COL_TEXT : (st->left_click ? COL_BLUE_CORE : COL_GREEN_CORE);
        DrawCircle(tx, ty, 24.0f, outer);
        DrawCircle(tx, ty, 12.0f, inner);
    } else if (st->left_click) {
        DrawCircle(361, 232, 24.0f, COL_BLUE);
        DrawCircle(361, 232, 12.0f, COL_BLUE_CORE);
    }

    if (multi) {
        int tx2 = st->touch_y2;
        int ty2 = 479 - st->touch_x2;
        if (tx2 < 34) tx2 = 34;
        if (tx2 > 688) tx2 = 688;
        if (ty2 < 56) ty2 = 56;
        if (ty2 > 408) ty2 = 408;
        DrawCircle(tx2, ty2, 24.0f, COL_CYAN);
        DrawCircle(tx2, ty2, 12.0f, COL_TEXT);
    }
}

static void draw_keyboard(const HidState *st) {
    bool show_sym = st->kbd.symbols;
    bool show_shift = st->kbd.shift;

    for (int i = 0; i < st->kbd_key_count; i++) {
        const HidKeycap *k = &st->kbd_keys[i];
        if (k->footer_btn) continue;

        Rectangle r = {(float)k->x, (float)k->y, (float)k->w, (float)k->h};
        bool toggled =
            (strcmp(k->action, "toggle_shift") == 0 && show_shift) ||
            (strcmp(k->action, "toggle_sym") == 0 && show_sym) ||
            (strcmp(k->action, "toggle_ctrl") == 0 && st->kbd.ctrl) ||
            (strcmp(k->action, "toggle_alt") == 0 && st->kbd.alt) ||
            (strcmp(k->action, "toggle_gui") == 0 && st->kbd.gui);
        bool shift_locked = (strcmp(k->action, "toggle_shift") == 0 && st->kbd.shift_locked);
        bool pressed = (i == st->kbd.pressed);

        Color bg = COL_KEY_BG;
        Color bd = COL_BORDER;
        Color fg = COL_TEXT;
        if (pressed) {
            bg = COL_GREEN;
            bd = COL_GREEN_CORE;
            fg = COL_BG;
        } else if (shift_locked) {
            bg = COL_BLUE;
            bd = COL_BLUE_CORE;
            fg = COL_TEXT;
        } else if (toggled) {
            bg = COL_ACCENT_BG;
            bd = COL_CYAN;
            fg = COL_CYAN;
        }

        DrawRectangleRounded(r, 0.18f, 4, bg);
        DrawRectangleRoundedLinesEx(r, 0.18f, 4, 1.5f, bd);

        char lbl[16];
        snprintf(lbl, sizeof(lbl), "%s", (show_sym && k->sym[0]) ? k->sym : k->label);
        if (!show_sym && lbl[0] && lbl[1] == '\0' && isalpha((unsigned char)lbl[0])) {
            lbl[0] = (char)(show_shift ? toupper((unsigned char)lbl[0]) : tolower((unsigned char)lbl[0]));
        }

        int fsz = (strlen(lbl) > 3) ? 14 : (strlen(lbl) > 1 ? 16 : 22);
        draw_text_centered(lbl, k->x + k->w / 2, k->y + k->h / 2, fsz, fg);
    }
}

static void draw_bt_menu(const HidState *st) {
    DrawRectangle(0, 0, g_screen_w, 44, COL_PANEL);
    DrawLine(0, 44, g_screen_w, 44, COL_BORDER);
    DrawText("Bluetooth Devices", 20, 12, 20, COL_TEXT);

    char note[80];
    if (st->action_text[0]) {
        snprintf(note, sizeof(note), "%s", st->action_text);
    } else {
        snprintf(note, sizeof(note), "Discoverable as %s", st->device_name);
    }
    int nw = MeasureText(note, 14);
    DrawText(note, g_screen_w - nw - 20, 15, 14, st->action_text[0] ? COL_CYAN : COL_MUTED);

    if (st->bt_device_count == 0) {
        Rectangle box = {20.0f, 150.0f, 760.0f, 130.0f};
        DrawRectangleRounded(box, 0.08f, 6, COL_PANEL);
        DrawRectangleRoundedLinesEx(box, 0.08f, 6, 1.5f, COL_BORDER);
        draw_text_centered("No Paired Devices", 400, 198, 22, COL_TEXT);
        draw_text_centered("Pair in your PC or Phone Bluetooth settings", 400, 234, 15, COL_MUTED);
        return;
    }

    for (int i = 0; i < st->bt_device_count && i < HID_MAX_BT_DEVICES; i++) {
        const HidBtDevice *d = &st->bt_devices[i];
        float cy = 56.0f + (float)i * 94.0f;
        Rectangle card = {20.0f, cy, 760.0f, 84.0f};
        DrawRectangleRounded(card, 0.12f, 6, COL_PANEL);
        DrawRectangleRoundedLinesEx(card, 0.12f, 6, d->connected ? 2.0f : 1.5f, d->connected ? COL_GREEN : COL_BORDER);

        /* Badge */
        Rectangle badge = {36.0f, cy + 26.0f, 66.0f, 32.0f};
        DrawRectangleRounded(badge, 0.2f, 4, COL_ACCENT_BG);
        DrawRectangleRoundedLinesEx(badge, 0.2f, 4, 1.2f, d->is_phone ? COL_CYAN : COL_BLUE_CORE);
        draw_text_centered(d->is_phone ? "PHONE" : "PC", 69, (int)(cy + 42.0f), 12, d->is_phone ? COL_CYAN : COL_BLUE_CORE);

        DrawText(d->name[0] ? d->name : d->mac, 118, (int)(cy + 20.0f), 18, COL_TEXT);
        char sub[64];
        snprintf(sub, sizeof(sub), "%s  -  %s", d->mac, d->connected ? "Connected" : "Paired");
        DrawText(sub, 118, (int)(cy + 46.0f), 13, d->connected ? COL_GREEN_CORE : COL_MUTED);

        /* Connect / Disconnect button */
        Rectangle cbtn = {536.0f, cy + 22.0f, 126.0f, 40.0f};
        DrawRectangleRounded(cbtn, 0.18f, 4, d->connected ? COL_RED_BG : COL_ACCENT_BG);
        DrawRectangleRoundedLinesEx(cbtn, 0.18f, 4, 1.5f, d->connected ? COL_RED : COL_GREEN);
        draw_text_centered(
            d->connected ? "Disconnect" : "Connect",
            599,
            (int)(cy + 42.0f),
            14,
            d->connected ? COL_RED : COL_GREEN_CORE
        );

        /* Forget button */
        Rectangle fbtn = {672.0f, cy + 22.0f, 92.0f, 40.0f};
        DrawRectangleRounded(fbtn, 0.18f, 4, COL_KEY_BG);
        DrawRectangleRoundedLinesEx(fbtn, 0.18f, 4, 1.2f, COL_RED);
        draw_text_centered("Forget", 718, (int)(cy + 42.0f), 14, COL_RED);
    }
}

static void hid_draw(void) {
    const HidState *st = &g_ipc.state;
    ClearBackground(COL_BG);

    if (is_mode("bt_menu")) {
        draw_bt_menu(st);
    } else {
        draw_top_bar(st);
        draw_right_bar(st);
        if (is_mode("horizontal")) {
            draw_keyboard(st);
        } else {
            draw_trackpad(st);
        }
    }
    draw_bottom_bar(st);
}

static void hid_shutdown(void) {
    hid_ipc_send_pause(&g_ipc);
    hid_ipc_close(&g_ipc);
}

static bool hid_wants_close(void) {
    return g_wants_close;
}

/* ---------------- Exported Salamander Entrypoint ---------------- */

static const LlzPluginAPI g_plugin_api = {
    .name = "Car Thing HID",
    .description = "Bluetooth Classic HID Trackpad, Mouse & QWERTY Keyboard",
    .init = hid_init,
    .update = hid_update,
    .draw = hid_draw,
    .shutdown = hid_shutdown,
    .wants_close = hid_wants_close,
    .handles_back_button = true,
    .category = LLZ_CATEGORY_UTILITIES,
    .wants_refresh = NULL,
};

const LlzPluginAPI *LlzGetPlugin(void) {
    return &g_plugin_api;
}
