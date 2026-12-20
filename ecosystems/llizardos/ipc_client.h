#ifndef HID_IPC_CLIENT_H
#define HID_IPC_CLIENT_H

#include <stdbool.h>

#define HID_MAX_KBD_KEYS 56
#define HID_MAX_BT_DEVICES 4
#define HID_DEFAULT_SOCK_PATH "/tmp/carthing-hid.sock"

typedef struct {
    int x, y, w, h;
    char label[16];
    char sym[16];
    char action[24];
    bool footer_btn;
} HidKeycap;

typedef struct {
    char mac[24];
    char name[48];
    bool is_phone;
    bool connected;
} HidBtDevice;

typedef struct {
    bool shift;
    bool shift_locked;
    bool symbols;
    bool ctrl;
    bool alt;
    bool gui;
    int pressed;
} HidKbdState;

typedef struct {
    bool ipc_connected;
    bool active;
    bool evdev_enabled;
    bool connected;
    char version[24];
    char mode[32];
    char device_name[48];
    char host_name[48];
    char action_text[64];

    bool touch_active;
    bool has_touch_pos;
    int touch_x, touch_y;
    bool has_touch_pos2;
    int touch_x2, touch_y2;
    bool left_click;

    int btn_flash; /* -1 if none */
    int btn_held;  /* -1 if none */

    HidKbdState kbd;
    HidKeycap kbd_keys[HID_MAX_KBD_KEYS];
    int kbd_key_count;

    HidBtDevice bt_devices[HID_MAX_BT_DEVICES];
    int bt_device_count;
} HidState;

typedef struct {
    int fd;
    char sock_path[128];
    char rx_buf[32768];
    int rx_len;
    float reconnect_accum;
    HidState state;
} HidIpcClient;

void hid_ipc_init(HidIpcClient *client, const char *sock_path);
void hid_ipc_close(HidIpcClient *client);
bool hid_ipc_poll(HidIpcClient *client, float dt);

/* Exposed for unit testing JSON parsing without a socket */
bool hid_ipc_parse_state_line(HidState *st, const char *json_line);

/* Command senders (newline-delimited JSON to IPCBridge) */
bool hid_ipc_send_raw(HidIpcClient *client, const char *json_line);
bool hid_ipc_send_resume(HidIpcClient *client);
bool hid_ipc_send_pause(HidIpcClient *client);
bool hid_ipc_send_toggle_mode(HidIpcClient *client);
bool hid_ipc_send_set_mode(HidIpcClient *client, const char *mode);
bool hid_ipc_send_bt_list(HidIpcClient *client);
bool hid_ipc_send_bt_connect(HidIpcClient *client, const char *mac);
bool hid_ipc_send_bt_disconnect(HidIpcClient *client);
bool hid_ipc_send_bt_forget(HidIpcClient *client, const char *mac);
bool hid_ipc_send_input_touch(HidIpcClient *client, int raw_x, int raw_y, bool down, int slot);
bool hid_ipc_send_input_dial(HidIpcClient *client, int delta);
bool hid_ipc_send_input_button(HidIpcClient *client, int btn_id, bool down);

#endif /* HID_IPC_CLIENT_H */
