#define _POSIX_C_SOURCE 200809L

#include "ipc_client.h"

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

/* ---------------- Lightweight Zero-Dependency JSON Helpers ---------------- */

static const char *skip_ws(const char *p) {
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    return p;
}

static const char *find_key_in_range(const char *start, const char *end, const char *key) {
    char pat[64];
    int n = snprintf(pat, sizeof(pat), "\"%s\"", key);
    if (n <= 0 || n >= (int)sizeof(pat)) return NULL;

    const char *p = start;
    while (p < end) {
        const char *hit = strstr(p, pat);
        if (!hit || hit >= end) return NULL;
        const char *after = skip_ws(hit + n);
        if (after < end && *after == ':') {
            return skip_ws(after + 1);
        }
        p = hit + 1;
    }
    return NULL;
}

static const char *find_matching_delim(const char *open_pos, const char *end, char open_ch, char close_ch) {
    if (!open_pos || open_pos >= end || *open_pos != open_ch) return NULL;
    int depth = 0;
    bool in_str = false;
    for (const char *p = open_pos; p < end; p++) {
        if (*p == '"' && (p == open_pos || *(p - 1) != '\\')) {
            in_str = !in_str;
        } else if (!in_str) {
            if (*p == open_ch) depth++;
            else if (*p == close_ch) {
                depth--;
                if (depth == 0) return p;
            }
        }
    }
    return NULL;
}

static bool parse_json_string(const char *p, const char *end, char *out, size_t out_sz) {
    if (!p || p >= end || *p != '"' || out_sz == 0) return false;
    p++;
    size_t i = 0;
    while (p < end && *p != '"') {
        if (*p == '\\' && p + 1 < end) {
            p++;
            if (*p == 'u' && p + 4 < end) {
                /* Convert simple \uXXXX arrows/symbols used in keyboard layout */
                char hex[5] = {p[1], p[2], p[3], p[4], '\0'};
                unsigned int cp = (unsigned int)strtoul(hex, NULL, 16);
                const char *repl = NULL;
                if (cp == 0x2190) repl = "<";
                else if (cp == 0x2191) repl = "^";
                else if (cp == 0x2192) repl = ">";
                else if (cp == 0x2193) repl = "v";
                else if (cp == 0x2022) repl = "-";
                if (repl) {
                    if (i + 1 < out_sz) out[i++] = repl[0];
                } else if (cp < 0x80) {
                    if (i + 1 < out_sz) out[i++] = (char)cp;
                }
                p += 5;
                continue;
            }
        }
        if (i + 1 < out_sz) out[i++] = *p;
        p++;
    }
    out[i] = '\0';
    return true;
}

static bool parse_json_bool(const char *p, const char *end, bool *out) {
    if (!p || p >= end) return false;
    if (p + 4 <= end && strncmp(p, "true", 4) == 0) {
        *out = true;
        return true;
    }
    if (p + 5 <= end && strncmp(p, "false", 5) == 0) {
        *out = false;
        return true;
    }
    return false;
}

static bool parse_json_int(const char *p, const char *end, int *out, bool *is_null) {
    if (!p || p >= end) return false;
    if (p + 4 <= end && strncmp(p, "null", 4) == 0) {
        if (is_null) *is_null = true;
        return false;
    }
    if (is_null) *is_null = false;
    char *ep = NULL;
    long v = strtol(p, &ep, 10);
    if (ep == p) return false;
    *out = (int)v;
    return true;
}

static bool parse_int_pair(const char *p, const char *end, int *a, int *b) {
    if (!p || p >= end || *p != '[') return false;
    p = skip_ws(p + 1);
    char *ep = NULL;
    long v1 = strtol(p, &ep, 10);
    if (ep == p) return false;
    p = skip_ws(ep);
    if (p >= end || *p != ',') return false;
    p = skip_ws(p + 1);
    long v2 = strtol(p, &ep, 10);
    if (ep == p) return false;
    *a = (int)v1;
    *b = (int)v2;
    return true;
}

static void parse_kbd_keys_array(HidState *st, const char *arr_start, const char *arr_end) {
    st->kbd_key_count = 0;
    const char *p = skip_ws(arr_start + 1);
    while (p < arr_end && st->kbd_key_count < HID_MAX_KBD_KEYS) {
        p = skip_ws(p);
        if (p >= arr_end || *p != '{') break;
        const char *obj_end = find_matching_delim(p, arr_end, '{', '}');
        if (!obj_end) break;

        HidKeycap *k = &st->kbd_keys[st->kbd_key_count];
        memset(k, 0, sizeof(*k));

        const char *v = find_key_in_range(p, obj_end, "rect");
        if (v && *v == '[') {
            int vals[4] = {0, 0, 0, 0};
            const char *rp = skip_ws(v + 1);
            for (int i = 0; i < 4 && rp < obj_end; i++) {
                char *ep = NULL;
                vals[i] = (int)strtol(rp, &ep, 10);
                rp = skip_ws(ep);
                if (rp < obj_end && *rp == ',') rp = skip_ws(rp + 1);
            }
            k->x = vals[0];
            k->y = vals[1];
            k->w = vals[2];
            k->h = vals[3];
        }
        v = find_key_in_range(p, obj_end, "label");
        if (v) parse_json_string(v, obj_end, k->label, sizeof(k->label));
        v = find_key_in_range(p, obj_end, "sym");
        if (v) parse_json_string(v, obj_end, k->sym, sizeof(k->sym));
        v = find_key_in_range(p, obj_end, "action");
        if (v) parse_json_string(v, obj_end, k->action, sizeof(k->action));
        v = find_key_in_range(p, obj_end, "footer_btn");
        if (v) parse_json_bool(v, obj_end, &k->footer_btn);

        st->kbd_key_count++;
        p = skip_ws(obj_end + 1);
        if (p < arr_end && *p == ',') p++;
    }
}

static void parse_bt_devices_array(HidState *st, const char *arr_start, const char *arr_end) {
    st->bt_device_count = 0;
    const char *p = skip_ws(arr_start + 1);
    while (p < arr_end && st->bt_device_count < HID_MAX_BT_DEVICES) {
        p = skip_ws(p);
        if (p >= arr_end || *p != '{') break;
        const char *obj_end = find_matching_delim(p, arr_end, '{', '}');
        if (!obj_end) break;

        HidBtDevice *d = &st->bt_devices[st->bt_device_count];
        memset(d, 0, sizeof(*d));

        const char *v = find_key_in_range(p, obj_end, "mac");
        if (v) parse_json_string(v, obj_end, d->mac, sizeof(d->mac));
        v = find_key_in_range(p, obj_end, "name");
        if (v) parse_json_string(v, obj_end, d->name, sizeof(d->name));
        v = find_key_in_range(p, obj_end, "is_phone");
        if (v) parse_json_bool(v, obj_end, &d->is_phone);
        v = find_key_in_range(p, obj_end, "connected");
        if (v) parse_json_bool(v, obj_end, &d->connected);

        st->bt_device_count++;
        p = skip_ws(obj_end + 1);
        if (p < arr_end && *p == ',') p++;
    }
}

bool hid_ipc_parse_state_line(HidState *st, const char *json_line) {
    if (!st || !json_line) return false;
    const char *end = json_line + strlen(json_line);
    const char *v;

    v = find_key_in_range(json_line, end, "type");
    if (!v) return false;
    char msg_type[24] = {0};
    if (!parse_json_string(v, end, msg_type, sizeof(msg_type)) || strcmp(msg_type, "state") != 0) {
        return false;
    }

    if ((v = find_key_in_range(json_line, end, "version"))) parse_json_string(v, end, st->version, sizeof(st->version));
    if ((v = find_key_in_range(json_line, end, "mode"))) parse_json_string(v, end, st->mode, sizeof(st->mode));
    if ((v = find_key_in_range(json_line, end, "device_name"))) parse_json_string(v, end, st->device_name, sizeof(st->device_name));
    if ((v = find_key_in_range(json_line, end, "host_name"))) parse_json_string(v, end, st->host_name, sizeof(st->host_name));
    if ((v = find_key_in_range(json_line, end, "action_text"))) parse_json_string(v, end, st->action_text, sizeof(st->action_text));

    if ((v = find_key_in_range(json_line, end, "active"))) parse_json_bool(v, end, &st->active);
    if ((v = find_key_in_range(json_line, end, "evdev_enabled"))) parse_json_bool(v, end, &st->evdev_enabled);
    if ((v = find_key_in_range(json_line, end, "connected"))) parse_json_bool(v, end, &st->connected);
    if ((v = find_key_in_range(json_line, end, "touch_active"))) parse_json_bool(v, end, &st->touch_active);
    if ((v = find_key_in_range(json_line, end, "left_click"))) parse_json_bool(v, end, &st->left_click);

    if ((v = find_key_in_range(json_line, end, "touch_pos"))) {
        st->has_touch_pos = parse_int_pair(v, end, &st->touch_x, &st->touch_y);
    }
    if ((v = find_key_in_range(json_line, end, "touch_pos2"))) {
        st->has_touch_pos2 = parse_int_pair(v, end, &st->touch_x2, &st->touch_y2);
    }

    bool is_null = false;
    int iv = -1;
    if ((v = find_key_in_range(json_line, end, "btn_flash"))) {
        if (parse_json_int(v, end, &iv, &is_null)) st->btn_flash = iv;
        else if (is_null) st->btn_flash = -1;
    }
    if ((v = find_key_in_range(json_line, end, "btn_held"))) {
        if (parse_json_int(v, end, &iv, &is_null)) st->btn_held = iv;
        else if (is_null) st->btn_held = -1;
    }

    if ((v = find_key_in_range(json_line, end, "kbd_state")) && *v == '{') {
        const char *ks_end = find_matching_delim(v, end, '{', '}');
        if (ks_end) {
            const char *kv;
            if ((kv = find_key_in_range(v, ks_end, "shift"))) parse_json_bool(kv, ks_end, &st->kbd.shift);
            if ((kv = find_key_in_range(v, ks_end, "shift_locked"))) parse_json_bool(kv, ks_end, &st->kbd.shift_locked);
            if ((kv = find_key_in_range(v, ks_end, "symbols"))) parse_json_bool(kv, ks_end, &st->kbd.symbols);
            if ((kv = find_key_in_range(v, ks_end, "ctrl"))) parse_json_bool(kv, ks_end, &st->kbd.ctrl);
            if ((kv = find_key_in_range(v, ks_end, "alt"))) parse_json_bool(kv, ks_end, &st->kbd.alt);
            if ((kv = find_key_in_range(v, ks_end, "gui"))) parse_json_bool(kv, ks_end, &st->kbd.gui);
            if ((kv = find_key_in_range(v, ks_end, "pressed"))) {
                if (parse_json_int(kv, ks_end, &iv, &is_null)) st->kbd.pressed = iv;
                else if (is_null) st->kbd.pressed = -1;
            }
        }
    }

    if ((v = find_key_in_range(json_line, end, "kbd_keys")) && *v == '[') {
        const char *arr_end = find_matching_delim(v, end, '[', ']');
        if (arr_end) parse_kbd_keys_array(st, v, arr_end);
    }

    if ((v = find_key_in_range(json_line, end, "bt_devices")) && *v == '[') {
        const char *arr_end = find_matching_delim(v, end, '[', ']');
        if (arr_end) parse_bt_devices_array(st, v, arr_end);
    }

    return true;
}

/* ---------------- Non-Blocking Unix Domain Socket Client ---------------- */

static bool try_connect(HidIpcClient *client) {
    if (client->fd >= 0) return true;

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return false;

    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    snprintf(addr.sun_path, sizeof(addr.sun_path), "%s", client->sock_path);

    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return false;
    }

    int flags = fcntl(fd, F_GETFL, 0);
    if (flags >= 0) fcntl(fd, F_SETFL, flags | O_NONBLOCK);

    client->fd = fd;
    client->rx_len = 0;
    client->state.ipc_connected = true;
    return true;
}

void hid_ipc_init(HidIpcClient *client, const char *sock_path) {
    memset(client, 0, sizeof(*client));
    client->fd = -1;
    client->state.btn_flash = -1;
    client->state.btn_held = -1;
    client->state.kbd.pressed = -1;
    client->state.evdev_enabled = true;
    snprintf(client->state.version, sizeof(client->state.version), "v0.0.6");
    snprintf(client->state.mode, sizeof(client->state.mode), "vertical_dial_top");
    snprintf(client->state.device_name, sizeof(client->state.device_name), "Car Thing HID");

    const char *env_sock = getenv("CARTHING_HID_SOCK");
    const char *chosen = (sock_path && sock_path[0]) ? sock_path : (env_sock && env_sock[0] ? env_sock : HID_DEFAULT_SOCK_PATH);
    snprintf(client->sock_path, sizeof(client->sock_path), "%s", chosen);

    try_connect(client);
}

void hid_ipc_close(HidIpcClient *client) {
    if (!client) return;
    if (client->fd >= 0) {
        close(client->fd);
        client->fd = -1;
    }
    client->state.ipc_connected = false;
    client->rx_len = 0;
}

bool hid_ipc_poll(HidIpcClient *client, float dt) {
    if (!client) return false;

    if (client->fd < 0) {
        client->reconnect_accum += dt;
        if (client->reconnect_accum >= 1.5f) {
            client->reconnect_accum = 0.0f;
            if (try_connect(client)) {
                hid_ipc_send_resume(client);
            }
        }
        return false;
    }

    bool updated = false;
    for (;;) {
        int space = (int)sizeof(client->rx_buf) - 1 - client->rx_len;
        if (space <= 0) {
            client->rx_len = 0;
            space = (int)sizeof(client->rx_buf) - 1;
        }
        ssize_t n = recv(client->fd, client->rx_buf + client->rx_len, (size_t)space, 0);
        if (n > 0) {
            client->rx_len += (int)n;
            client->rx_buf[client->rx_len] = '\0';

            char *line_start = client->rx_buf;
            char *nl;
            while ((nl = strchr(line_start, '\n')) != NULL) {
                *nl = '\0';
                if (hid_ipc_parse_state_line(&client->state, line_start)) {
                    updated = true;
                }
                line_start = nl + 1;
            }
            int remaining = (int)(client->rx_buf + client->rx_len - line_start);
            if (remaining > 0 && line_start != client->rx_buf) {
                memmove(client->rx_buf, line_start, (size_t)remaining);
            }
            client->rx_len = remaining;
            client->rx_buf[client->rx_len] = '\0';
        } else if (n == 0) {
            hid_ipc_close(client);
            break;
        } else {
            if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
                hid_ipc_close(client);
            }
            break;
        }
    }
    return updated;
}

bool hid_ipc_send_raw(HidIpcClient *client, const char *json_line) {
    if (!client || client->fd < 0 || !json_line) return false;
    char out[512];
    int n = snprintf(out, sizeof(out), "%s\n", json_line);
    if (n <= 0 || n >= (int)sizeof(out)) return false;
    ssize_t sent = send(client->fd, out, (size_t)n, MSG_NOSIGNAL);
    if (sent < 0) {
        if (errno != EAGAIN && errno != EWOULDBLOCK) hid_ipc_close(client);
        return false;
    }
    return true;
}

bool hid_ipc_send_resume(HidIpcClient *client) {
    return hid_ipc_send_raw(client, "{\"cmd\":\"resume\"}");
}

bool hid_ipc_send_pause(HidIpcClient *client) {
    return hid_ipc_send_raw(client, "{\"cmd\":\"pause\"}");
}

bool hid_ipc_send_toggle_mode(HidIpcClient *client) {
    return hid_ipc_send_raw(client, "{\"cmd\":\"toggle_mode\"}");
}

bool hid_ipc_send_set_mode(HidIpcClient *client, const char *mode) {
    char buf[128];
    snprintf(buf, sizeof(buf), "{\"cmd\":\"set_mode\",\"mode\":\"%s\"}", mode ? mode : "");
    return hid_ipc_send_raw(client, buf);
}

bool hid_ipc_send_bt_list(HidIpcClient *client) {
    return hid_ipc_send_raw(client, "{\"cmd\":\"bt_list\"}");
}

bool hid_ipc_send_bt_connect(HidIpcClient *client, const char *mac) {
    char buf[128];
    snprintf(buf, sizeof(buf), "{\"cmd\":\"bt_connect\",\"mac\":\"%s\"}", mac ? mac : "");
    return hid_ipc_send_raw(client, buf);
}

bool hid_ipc_send_bt_disconnect(HidIpcClient *client) {
    return hid_ipc_send_raw(client, "{\"cmd\":\"bt_disconnect\"}");
}

bool hid_ipc_send_bt_forget(HidIpcClient *client, const char *mac) {
    char buf[128];
    snprintf(buf, sizeof(buf), "{\"cmd\":\"bt_forget\",\"mac\":\"%s\"}", mac ? mac : "");
    return hid_ipc_send_raw(client, buf);
}

bool hid_ipc_send_input_touch(HidIpcClient *client, int raw_x, int raw_y, bool down, int slot) {
    char buf[160];
    snprintf(
        buf,
        sizeof(buf),
        "{\"cmd\":\"input_touch\",\"raw_x\":%d,\"raw_y\":%d,\"down\":%s,\"slot\":%d}",
        raw_x,
        raw_y,
        down ? "true" : "false",
        slot
    );
    return hid_ipc_send_raw(client, buf);
}

bool hid_ipc_send_input_dial(HidIpcClient *client, int delta) {
    char buf[96];
    snprintf(buf, sizeof(buf), "{\"cmd\":\"input_dial\",\"delta\":%d}", delta);
    return hid_ipc_send_raw(client, buf);
}

bool hid_ipc_send_input_button(HidIpcClient *client, int btn_id, bool down) {
    char buf[112];
    snprintf(
        buf,
        sizeof(buf),
        "{\"cmd\":\"input_button\",\"id\":%d,\"down\":%s}",
        btn_id,
        down ? "true" : "false"
    );
    return hid_ipc_send_raw(client, buf);
}
