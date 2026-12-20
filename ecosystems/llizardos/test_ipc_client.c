#include "ipc_client.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    HidState st;
    memset(&st, 0, sizeof(st));
    st.btn_flash = -1;
    st.btn_held = -1;
    st.kbd.pressed = -1;

    const char *sample =
        "{\"type\":\"state\",\"version\":\"v0.0.6\",\"active\":true,\"mode\":\"horizontal\","
        "\"connected\":true,\"device_name\":\"Car Thing HID\",\"host_name\":\"My-PC\","
        "\"action_text\":\"Connected\",\"touch_active\":true,\"touch_pos\":[120,340],"
        "\"touch_pos2\":[180,410],\"left_click\":false,\"btn_flash\":2,\"btn_held\":null,"
        "\"kbd_state\":{\"shift\":true,\"shift_locked\":true,\"symbols\":false,"
        "\"ctrl\":true,\"alt\":false,\"gui\":false,\"pressed\":3},"
        "\"kbd_keys\":["
        "{\"rect\":[8,28,64,72],\"label\":\"Q\",\"sym\":\"1\",\"action\":\"key\"},"
        "{\"rect\":[610,360,50,42],\"label\":\"\\u2190\",\"sym\":\"\",\"action\":\"left\"}"
        "],"
        "\"bt_devices\":["
        "{\"mac\":\"AA:BB:CC:11:22:33\",\"name\":\"My-PC\",\"is_phone\":false,\"connected\":true},"
        "{\"mac\":\"11:22:33:44:55:66\",\"name\":\"My-Phone\",\"is_phone\":true,\"connected\":false}"
        "]}";

    assert(hid_ipc_parse_state_line(&st, sample) == true);
    assert(strcmp(st.version, "v0.0.6") == 0);
    assert(strcmp(st.mode, "horizontal") == 0);
    assert(st.active == true);
    assert(st.connected == true);
    assert(strcmp(st.host_name, "My-PC") == 0);
    assert(st.touch_active == true);
    assert(st.has_touch_pos == true && st.touch_x == 120 && st.touch_y == 340);
    assert(st.has_touch_pos2 == true && st.touch_x2 == 180 && st.touch_y2 == 410);
    assert(st.btn_flash == 2 && st.btn_held == -1);
    assert(st.kbd.shift == true && st.kbd.shift_locked == true && st.kbd.ctrl == true && st.kbd.pressed == 3);
    assert(st.kbd_key_count == 2);
    assert(st.kbd_keys[0].x == 8 && st.kbd_keys[0].w == 64 && strcmp(st.kbd_keys[0].label, "Q") == 0);
    assert(strcmp(st.kbd_keys[1].label, "<") == 0);
    assert(st.bt_device_count == 2);
    assert(strcmp(st.bt_devices[0].mac, "AA:BB:CC:11:22:33") == 0 && st.bt_devices[0].connected == true);
    assert(st.bt_devices[1].is_phone == true && st.bt_devices[1].connected == false);

    printf("llizardOS C IPC parser unit test PASSED!\n");
    return 0;
}
