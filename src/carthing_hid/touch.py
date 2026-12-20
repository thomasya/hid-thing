"""Single-finger trackpad motion/tap and 2-finger multi-touch gesture engine."""

import time

from .constants import (
    ABS_MT_POSITION_X,
    ABS_MT_POSITION_Y,
    ABS_MT_SLOT,
    ABS_MT_TRACKING_ID,
    ABS_X,
    ABS_Y,
    BTN_TOUCH,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    MODE_BT_MENU,
    MODE_HORIZONTAL_PAD,
    MODE_KEYBOARD,
    MODE_VERTICAL_PAD,
)


class TouchEngine:
    """Processes tlsc6x_dbg evdev touch events into cursor motion, clicks, and 2-finger gestures."""

    def __init__(self, controller):
        self.ctrl = controller
        tp_cfg = controller.config.get("touchpad", {})
        self.sens_x = float(tp_cfg.get("sensitivity_x", 1.3))
        self.sens_y = float(tp_cfg.get("sensitivity_y", 1.3))
        self.deadzone_px = int(tp_cfg.get("deadzone_px", 1))
        self.pinch_step_px = max(4.0, float(tp_cfg.get("pinch_step_px", 18.0)))
        self.scroll_step_px = max(4.0, float(tp_cfg.get("scroll_step_px", 20.0)))

        # Single-finger state
        self.active = False
        self.last_x = None
        self.last_y = None
        self.last_time = 0.0
        self.start_time = 0.0
        self.has_moved = False
        self.curr_raw_x = None
        self.curr_raw_y = None
        self.dirty = False

        # 2-finger multi-touch state
        self.curr_slot = 0
        self.slots = {
            0: {"active": False, "x": None, "y": None, "last_time": 0.0},
            1: {"active": False, "x": None, "y": None, "last_time": 0.0},
        }
        self.two_finger_active = False
        self.two_finger_start = 0.0
        self.two_finger_moved = False
        self.two_finger_gesture = None  # None | "scroll" | "pinch"
        self.two_finger_max_delta = 0.0
        self.two_finger_start_mx = 0.0
        self.two_finger_start_my = 0.0
        self.two_finger_start_dist = 0.0
        self.two_finger_last_my = None
        self.two_finger_last_dist = None
        self.two_finger_scroll_acc = 0.0
        self.two_finger_zoom_acc = 0.0
        self.two_finger_cooldown = 0.0

    def process_event(self, ev_type, code, val):
        now_ev = time.time()
        if ev_type == EV_ABS:
            if code == ABS_MT_SLOT:
                self.curr_slot = 0 if val == 0 else 1
            elif code in (ABS_MT_POSITION_X, ABS_X):
                s = self.slots[self.curr_slot]
                s["x"] = val
                s["active"] = True
                s["last_time"] = now_ev
                if self.curr_slot == 0:
                    self.curr_raw_x = val
                self.dirty = True
            elif code in (ABS_MT_POSITION_Y, ABS_Y):
                s = self.slots[self.curr_slot]
                s["y"] = val
                s["active"] = True
                s["last_time"] = now_ev
                if self.curr_slot == 0:
                    self.curr_raw_y = val
                self.dirty = True
            elif code == ABS_MT_TRACKING_ID:
                s = self.slots[self.curr_slot]
                if val >= 0:
                    s["active"] = True
                    s["last_time"] = now_ev
                    if not self.active:
                        self._on_down()
                else:
                    s["active"] = False
                    if self.two_finger_active:
                        self._end_two_finger()
                    if not self.slots[0]["active"] and not self.slots[1]["active"]:
                        self._on_up()
                        self.dirty = False
        elif ev_type == EV_KEY and code == BTN_TOUCH:
            if val == 1:
                if not self.active:
                    self._on_down()
            else:
                self.slots[0]["active"] = False
                self.slots[1]["active"] = False
                if self.two_finger_active:
                    self._end_two_finger()
                self._on_up()
                self.dirty = False
        elif ev_type == EV_SYN and self.dirty:
            both_active = (
                self.ctrl.mode in (MODE_VERTICAL_PAD, MODE_HORIZONTAL_PAD)
                and self.slots[0]["active"]
                and self.slots[1]["active"]
            )
            if both_active:
                self.last_time = now_ev
                self._handle_two_finger_frame()
            elif self.curr_raw_x is not None and self.curr_raw_y is not None:
                if self.two_finger_active:
                    self._end_two_finger()
                if not self.active:
                    self._on_down()
                self._on_motion(self.curr_raw_x, self.curr_raw_y)
            self.dirty = False

    def check_timeouts(self):
        now_rel = time.time()
        timeout_s = 0.22 if self.two_finger_active else 0.14
        for sl in (0, 1):
            if self.slots[sl]["active"] and (now_rel - self.slots[sl]["last_time"] > timeout_s):
                self.slots[sl]["active"] = False
                if self.two_finger_active:
                    self._end_two_finger()
        if self.active and (now_rel - self.last_time > timeout_s):
            if self.two_finger_active:
                self._end_two_finger()
            self._on_up()

    def _on_down(self):
        self.active = True
        self.start_time = time.time()
        self.last_time = self.start_time
        self.has_moved = False

    def _handle_two_finger_frame(self):
        s0, s1 = self.slots[0], self.slots[1]
        if s0["x"] is None or s0["y"] is None or s1["x"] is None or s1["y"] is None:
            return
        now = time.time()
        if self.ctrl.mode == MODE_VERTICAL_PAD:
            x0, y0 = 479 - s0["x"], 799 - s0["y"]
            x1, y1 = 479 - s1["x"], 799 - s1["y"]
        else:
            x0, y0 = s0["y"], 479 - s0["x"]
            x1, y1 = s1["y"], 479 - s1["x"]

        mx = (x0 + x1) * 0.5
        my = (y0 + y1) * 0.5
        dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5

        self.ctrl.ui_update(touch_active=True, touch_pos=(s0["x"], s0["y"]), touch_pos2=(s1["x"], s1["y"]))

        if not self.two_finger_active:
            self.two_finger_active = True
            self.two_finger_start = now
            self.two_finger_moved = False
            self.two_finger_gesture = None
            self.two_finger_max_delta = 0.0
            self.two_finger_start_mx = mx
            self.two_finger_start_my = my
            self.two_finger_start_dist = dist
            self.two_finger_last_my = my
            self.two_finger_last_dist = dist
            self.two_finger_scroll_acc = 0.0
            self.two_finger_zoom_acc = 0.0
            self.last_x = None
            self.last_y = None
            return

        total_pinch = abs(dist - self.two_finger_start_dist)
        total_scroll = abs(my - self.two_finger_start_my)
        total_pan = abs(mx - self.two_finger_start_mx)
        self.two_finger_max_delta = max(self.two_finger_max_delta, total_pinch, total_scroll, total_pan)

        # Any movement > 6px immediately disqualifies 2-finger tap right-click
        if self.two_finger_max_delta > 6.0:
            self.two_finger_moved = True

        # Lock gesture mode cleanly once cumulative motion reaches 14px
        if self.two_finger_gesture is None:
            if total_pinch >= 14.0 and total_pinch >= total_scroll * 0.85:
                self.two_finger_gesture = "pinch"
                self.two_finger_zoom_acc = dist - self.two_finger_start_dist
                self.two_finger_scroll_acc = 0.0
            elif total_scroll >= 14.0:
                self.two_finger_gesture = "scroll"
                self.two_finger_scroll_acc = my - self.two_finger_start_my
                self.two_finger_zoom_acc = 0.0

        dmy = my - self.two_finger_last_my
        ddist = dist - self.two_finger_last_dist
        self.two_finger_last_my = my
        self.two_finger_last_dist = dist

        if self.two_finger_gesture == "pinch":
            self.two_finger_zoom_acc += ddist
            while abs(self.two_finger_zoom_acc) >= self.pinch_step_px:
                step = 1 if self.two_finger_zoom_acc > 0 else -1
                self.two_finger_zoom_acc -= self.pinch_step_px * step
                print(f"[*] [2-Finger Pinch] -> {'ZOOM IN' if step > 0 else 'ZOOM OUT'}")
                self.ctrl.bt.send_ctrl_wheel(step)
        elif self.two_finger_gesture == "scroll":
            self.two_finger_scroll_acc += dmy
            while abs(self.two_finger_scroll_acc) >= self.scroll_step_px:
                step = 1 if self.two_finger_scroll_acc > 0 else -1
                self.two_finger_scroll_acc -= self.scroll_step_px * step
                print(f"[*] [2-Finger Scroll] -> {'UP' if step > 0 else 'DOWN'}")
                self.ctrl.bt.send_mouse(buttons=0, dx=0, dy=0, wheel=step)

    def _end_two_finger(self):
        if not self.two_finger_active:
            return
        duration_ms = (time.time() - self.two_finger_start) * 1000.0
        if (
            (self.two_finger_gesture is None)
            and (not self.two_finger_moved)
            and (self.two_finger_max_delta <= 6.0)
            and duration_ms < 220.0
        ):
            print("[*] [2-Finger Tap] -> Mouse Right Click")
            self.ctrl.ui_update(btn_flash=2)
            self.ctrl.bt.send_mouse(buttons=0x02, dx=0, dy=0, wheel=0)
            time.sleep(0.02)
            self.ctrl.bt.send_mouse(buttons=0x00, dx=0, dy=0, wheel=0)
        self.two_finger_active = False
        self.two_finger_gesture = None
        self.two_finger_max_delta = 0.0
        self.two_finger_last_my = None
        self.two_finger_last_dist = None
        self.two_finger_scroll_acc = 0.0
        self.two_finger_zoom_acc = 0.0
        self.two_finger_cooldown = time.time() + 0.16
        self.last_x = None
        self.last_y = None
        self.has_moved = True
        self.ctrl.ui_update(touch_pos2=None)

    def _on_motion(self, raw_x, raw_y):
        now = time.time()
        self.last_time = now

        if self.ctrl.mode == MODE_BT_MENU:
            self.last_x = raw_x
            self.last_y = raw_y
            self.ctrl.ui_update(touch_active=True, touch_pos=(raw_x, raw_y))
            return

        if self.ctrl.mode == MODE_KEYBOARD:
            self.ctrl.ui_update(touch_active=True, touch_pos=(raw_x, raw_y))
            self.ctrl.kbd.handle_motion(raw_x, raw_y, self.ctrl.bt.is_connected)
            return

        if now < self.two_finger_cooldown:
            self.last_x = raw_x
            self.last_y = raw_y
            return

        if self.last_x is None or self.last_y is None:
            self.last_x = raw_x
            self.last_y = raw_y
            return

        dx_raw = raw_x - self.last_x
        dy_raw = raw_y - self.last_y

        if self.ctrl.mode == MODE_VERTICAL_PAD:
            dx = -dx_raw * self.sens_x
            dy = -dy_raw * self.sens_y
        else:
            dx = dy_raw * self.sens_x
            dy = -dx_raw * self.sens_y

        self.ctrl.ui_update(touch_active=True, touch_pos=(raw_x, raw_y), touch_pos2=None)

        if (dx_raw * dx_raw + dy_raw * dy_raw) < (self.deadzone_px * self.deadzone_px):
            return

        self.has_moved = True
        status = "SENT TO HOST" if self.ctrl.bt.is_connected else "READY (Bluetooth Waiting)"
        print(f"[*] [Touch Move] Raw=({raw_x}, {raw_y}) -> Cursor=(dx={int(dx):+3d}, dy={int(dy):+3d}) [{status}]")
        self.ctrl.bt.send_mouse(buttons=self.ctrl.held_mouse_buttons, dx=dx, dy=dy, wheel=0)
        self.last_x = raw_x
        self.last_y = raw_y

    def _on_up(self):
        if not self.active:
            return
        if self.ctrl.mode == MODE_BT_MENU:
            lx, ly = self.last_x, self.last_y
            self.active = False
            self.last_x = None
            self.last_y = None
            self.ctrl.ui_update(touch_active=False)
            if lx is not None and ly is not None:
                self.ctrl.handle_bt_menu_tap(ly, 479 - lx)
            return

        if self.ctrl.mode == MODE_KEYBOARD:
            self.active = False
            self.last_x = None
            self.last_y = None
            self.ctrl.ui_update(touch_active=False)
            self.ctrl.kbd.handle_release()
            return

        duration_ms = (time.time() - self.start_time) * 1000.0
        if (not self.has_moved) and duration_ms < 320.0:
            # Check unified landscape chrome buttons (px = raw_y, py = 479 - raw_x)
            if self.last_x is not None and self.last_y is not None:
                px = self.last_y
                py = 479 - self.last_x
                # Bottom-right "BT Devices" button (x=610..714, clear of DeskThing's bottom-left overlay)
                if 606 <= px <= 720 and 440 <= py <= 479:
                    self.active = False
                    self.last_x = None
                    self.last_y = None
                    self.ctrl.ui_update(touch_active=False)
                    self.ctrl.open_bt_menu()
                    return
                # Right-bar "Back / Next Mode" button
                if 720 <= px <= 799 and 282 <= py <= 438:
                    self.active = False
                    self.last_x = None
                    self.last_y = None
                    self.ctrl.ui_update(touch_active=False)
                    self.ctrl.toggle_mode()
                    return

            print("[*] [Touch Tap] -> Mouse Left Click")
            self.ctrl.ui_update(left_click=True)
            self.ctrl.bt.send_mouse(buttons=0x01, dx=0, dy=0, wheel=0)
            time.sleep(0.02)
            self.ctrl.bt.send_mouse(buttons=0x00, dx=0, dy=0, wheel=0)

        self.active = False
        self.last_x = None
        self.last_y = None
        self.ctrl.ui_update(touch_active=False)
