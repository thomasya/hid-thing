"""
Touchpad Engine for Vertical Touchpad Mode (Dial at Top) - Zero Dependencies
Transforms raw digitizer coordinates, handles 90-degree counter-clockwise rotation,
applies deadband smoothing, and generates relative mouse movement and tap clicks.
"""
import math
import time

EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
EV_ABS = 0x03

ABS_X              = 0x00
ABS_Y              = 0x01
ABS_MT_SLOT        = 0x2f
ABS_MT_POSITION_X  = 0x35 # 53
ABS_MT_POSITION_Y  = 0x36 # 54
ABS_MT_TRACKING_ID = 0x39 # 57

BTN_TOUCH = 0x14a

class TouchpadEngine:
    def __init__(self, config: dict, on_mouse_event, on_mode_toggle):
        self.config = config
        self.on_mouse = on_mouse_event
        self.on_mode_toggle = on_mode_toggle

        mouse_cfg = config.get("mouse", {})
        self.sens_x = mouse_cfg.get("sensitivity_x", 1.4)
        self.sens_y = mouse_cfg.get("sensitivity_y", 1.4)
        self.deadzone_sq = mouse_cfg.get("deadzone_radius_px", 3) ** 2
        self.tap_enabled = mouse_cfg.get("tap_to_click_enabled", True)
        self.tap_max_ms = mouse_cfg.get("tap_max_duration_ms", 200)
        self.tap_max_dist = mouse_cfg.get("tap_max_distance_px", 12)

        self.raw_x = None
        self.raw_y = None
        self.start_rot_x = None
        self.start_rot_y = None
        self.prev_rot_x = None
        self.prev_rot_y = None
        self.touch_start_time = None
        self.is_touching = False
        self.held_buttons = 0

    def rotate_to_vertical(self, raw_x, raw_y):
        """
        Transforms raw landscape digitizer coordinates (0-800 X, 0-480 Y)
        into portrait coordinates (0-480 X, 0-800 Y) with the physical dial AT THE TOP.
        Rotation: 90 deg counter-clockwise:
          X_rot = raw_y
          Y_rot = 800 - raw_x
        """
        rot_x = max(0, min(480, int(raw_y)))
        rot_y = max(0, min(800, int(800 - raw_x)))
        return rot_x, rot_y

    def handle_touch_event(self, event):
        """Processes EV_ABS and EV_KEY events from the touchscreen."""
        if event.type == EV_ABS:
            if event.code in (ABS_X, ABS_MT_POSITION_X):
                self.raw_x = event.value
            elif event.code in (ABS_Y, ABS_MT_POSITION_Y):
                self.raw_y = event.value
            elif event.code == ABS_MT_TRACKING_ID:
                if event.value >= 0:
                    self._on_touch_down()
                else:
                    self._on_touch_up()

        elif event.type == EV_KEY:
            if event.code == BTN_TOUCH:
                if event.value == 1:
                    self._on_touch_down()
                elif event.value == 0:
                    self._on_touch_up()

        elif event.type == EV_SYN:
            if self.is_touching and self.raw_x is not None and self.raw_y is not None:
                self._process_motion()

    def _on_touch_down(self):
        if self.raw_x is not None and self.raw_y is not None:
            rx, ry = self.rotate_to_vertical(self.raw_x, self.raw_y)
            self.start_rot_x = rx
            self.start_rot_y = ry
            self.prev_rot_x = rx
            self.prev_rot_y = ry
            self.touch_start_time = time.time()
            self.is_touching = True

            # Bottom soft buttons check
            if ry >= 750:
                self.on_mode_toggle()
            elif ry >= 680:
                if rx < 240:
                    self.held_buttons |= 0x01
                else:
                    self.held_buttons |= 0x02
                self.on_mouse(self.held_buttons, 0, 0, 0)

    def _process_motion(self):
        rx, ry = self.rotate_to_vertical(self.raw_x, self.raw_y)
        if self.prev_rot_x is None or self.prev_rot_y is None:
            self.prev_rot_x = rx
            self.prev_rot_y = ry
            return

        if ry >= 680:
            self.prev_rot_x = rx
            self.prev_rot_y = ry
            return

        dx_raw = rx - self.prev_rot_x
        dy_raw = ry - self.prev_rot_y

        dist_sq = dx_raw * dx_raw + dy_raw * dy_raw
        if dist_sq < self.deadzone_sq:
            return

        dx = dx_raw * self.sens_x
        dy = dy_raw * self.sens_y

        self.on_mouse(self.held_buttons, dx, dy, 0)
        self.prev_rot_x = rx
        self.prev_rot_y = ry

    def _on_touch_up(self):
        if not self.is_touching:
            return

        now = time.time()
        if self.tap_enabled and self.start_rot_x is not None and self.prev_rot_x is not None:
            elapsed_ms = (now - self.touch_start_time) * 1000.0
            dist = math.hypot(self.prev_rot_x - self.start_rot_x, self.prev_rot_y - self.start_rot_y)

            if self.start_rot_y < 680 and elapsed_ms < self.tap_max_ms and dist < self.tap_max_dist:
                self.on_mouse(0x01, 0, 0, 0)
                time.sleep(0.015)
                self.on_mouse(0x00, 0, 0, 0)

        if self.held_buttons != 0:
            self.held_buttons = 0
            self.on_mouse(0x00, 0, 0, 0)

        self.is_touching = False
        self.start_rot_x = None
        self.start_rot_y = None
        self.prev_rot_x = None
        self.prev_rot_y = None
