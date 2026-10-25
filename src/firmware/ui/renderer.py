"""
Direct Linux Framebuffer (/dev/fb0) Renderer via Pygame
Renders:
- Vertical Touchpad Mode (480x800 with dial at top)
- Horizontal Keyboard Mode (800x480 landscape QWERTY)
"""
import os
import pygame

COLOR_BG = (12, 14, 18)
COLOR_CARD = (24, 28, 36)
COLOR_BORDER = (45, 52, 66)
COLOR_TEXT_PRIMARY = (240, 243, 246)
COLOR_TEXT_MUTED = (140, 148, 160)
COLOR_ACCENT = (29, 185, 84) # Spotify Green
COLOR_ACCENT_DIM = (20, 120, 56)
COLOR_ACTIVE_KEY = (40, 50, 70)
COLOR_TOUCH_GLOW = (29, 185, 84)

class FramebufferRenderer:
    def __init__(self, fb_device="/dev/fb0"):
        os.environ["SDL_FBDEV"] = fb_device
        os.environ["SDL_VIDEODRIVER"] = "fbcon" if os.path.exists(fb_device) else "dummy"

        pygame.init()
        pygame.font.init()

        # Try to initialize at native 800x480
        try:
            self.screen = pygame.display.set_mode((800, 480))
        except Exception:
            self.screen = pygame.Surface((800, 480))

        pygame.mouse.set_visible(False)
        self.font_sm = pygame.font.SysFont("sans-serif", 16)
        self.font_md = pygame.font.SysFont("sans-serif", 22, bold=True)
        self.font_lg = pygame.font.SysFont("sans-serif", 28, bold=True)

    def render_vertical_touchpad(self, is_connected: bool, peer_name: str, touch_pos, held_buttons: int):
        """
        Renders the 480x800 vertical UI onto an offscreen surface,
        then rotates it 90 degrees counter-clockwise so that when the Car Thing
        is held vertically with the dial at the top, the orientation is upright.
        """
        vert_surface = pygame.Surface((480, 800))
        vert_surface.fill(COLOR_BG)

        # 1. Top Dial Notice & Status (Y: 0 to 60)
        pygame.draw.rect(vert_surface, (18, 22, 28), (0, 0, 480, 60))
        pygame.draw.line(vert_surface, COLOR_BORDER, (0, 60), (480, 60))

        # Dial indicator at the top
        dial_lbl = self.font_sm.render("▲ TOP DIAL: SCROLL WHEEL / VOL", True, COLOR_TEXT_MUTED)
        vert_surface.blit(dial_lbl, (15, 8))

        # BT status pill
        status_color = COLOR_ACCENT if is_connected else (220, 150, 30)
        status_text = f"● Connected: {peer_name or 'PC'}" if is_connected else "○ Bluetooth: Discoverable"
        st_surf = self.font_md.render(status_text, True, status_color)
        vert_surface.blit(st_surf, (15, 28))

        # 2. Main Trackpad Canvas (Y: 60 to 680)
        pad_rect = pygame.Rect(16, 76, 448, 590)
        pygame.draw.rect(vert_surface, COLOR_CARD, pad_rect, border_radius=12)
        pygame.draw.rect(vert_surface, COLOR_BORDER, pad_rect, width=1, border_radius=12)

        # Trackpad instructions watermark
        hint_surf = self.font_md.render("TOUCHPAD SURFACE", True, (60, 68, 82))
        hint_rect = hint_surf.get_rect(center=pad_rect.center)
        vert_surface.blit(hint_surf, hint_rect)

        hint2 = self.font_sm.render("Tap = Left Click | Drag = Move Cursor", True, (50, 58, 70))
        vert_surface.blit(hint2, (hint_rect.x - 20, hint_rect.y + 35))

        # Touch glow ripple
        if touch_pos:
            tx, ty = touch_pos
            if pad_rect.collidepoint(tx, ty):
                pygame.draw.circle(vert_surface, COLOR_TOUCH_GLOW, (tx, ty), 32, width=3)
                pygame.draw.circle(vert_surface, (29, 185, 84, 120), (tx, ty), 10)

        # 3. Soft Click Buttons (Y: 680 to 745)
        left_btn = pygame.Rect(16, 680, 218, 65)
        right_btn = pygame.Rect(246, 680, 218, 65)

        l_bg = COLOR_ACTIVE_KEY if (held_buttons & 0x01) else COLOR_CARD
        r_bg = COLOR_ACTIVE_KEY if (held_buttons & 0x02) else COLOR_CARD

        pygame.draw.rect(vert_surface, l_bg, left_btn, border_radius=8)
        pygame.draw.rect(vert_surface, COLOR_BORDER, left_btn, width=1, border_radius=8)
        l_txt = self.font_md.render("LEFT CLICK", True, COLOR_TEXT_PRIMARY)
        vert_surface.blit(l_txt, l_txt.get_rect(center=left_btn.center))

        pygame.draw.rect(vert_surface, r_bg, right_btn, border_radius=8)
        pygame.draw.rect(vert_surface, COLOR_BORDER, right_btn, width=1, border_radius=8)
        r_txt = self.font_md.render("RIGHT CLICK", True, COLOR_TEXT_PRIMARY)
        vert_surface.blit(r_txt, r_txt.get_rect(center=right_btn.center))

        # 4. Mode Switch Button (Y: 755 to 795)
        toggle_btn = pygame.Rect(16, 752, 448, 42)
        pygame.draw.rect(vert_surface, (32, 40, 54), toggle_btn, border_radius=8)
        pygame.draw.rect(vert_surface, COLOR_ACCENT_DIM, toggle_btn, width=1, border_radius=8)
        tog_txt = self.font_sm.render("⇄ SWITCH TO HORIZONTAL KEYBOARD", True, COLOR_ACCENT)
        vert_surface.blit(tog_txt, tog_txt.get_rect(center=toggle_btn.center))

        # Rotate the 480x800 surface into 800x480 native framebuffer
        # 90 degrees counter-clockwise
        rotated_surface = pygame.transform.rotate(vert_surface, 90)
        self.screen.blit(rotated_surface, (0, 0))
        pygame.display.flip()

    def render_horizontal_keyboard(self, is_connected: bool, peer_name: str, kb_engine):
        """Renders 800x480 landscape keyboard layout."""
        self.screen.fill(COLOR_BG)

        # 1. Header (Y: 0 to 45)
        pygame.draw.rect(self.screen, (18, 22, 28), (0, 0, 800, 48))
        pygame.draw.line(self.screen, COLOR_BORDER, (0, 48), (800, 48))

        status_color = COLOR_ACCENT if is_connected else (220, 150, 30)
        status_text = f"● Connected: {peer_name or 'PC'}" if is_connected else "○ Bluetooth: Discoverable"
        st_surf = self.font_md.render(status_text, True, status_color)
        self.screen.blit(st_surf, (15, 12))

        # 2. Render all keyboard keys
        for key in kb_engine.keys:
            x, y, w, h = key.rect
            is_pressed = (kb_engine.pressed_key == key)

            if key.action == "toggle_mode":
                bg = (32, 40, 54)
                border = COLOR_ACCENT_DIM
                txt_col = COLOR_ACCENT
            elif key.action == "toggle_shift" and kb_engine.shift_active:
                bg = COLOR_ACCENT_DIM
                border = COLOR_ACCENT
                txt_col = (255, 255, 255)
            elif key.action == "toggle_ctrl" and kb_engine.ctrl_active:
                bg = COLOR_ACCENT_DIM
                border = COLOR_ACCENT
                txt_col = (255, 255, 255)
            elif key.action == "toggle_alt" and kb_engine.alt_active:
                bg = COLOR_ACCENT_DIM
                border = COLOR_ACCENT
                txt_col = (255, 255, 255)
            elif key.action == "toggle_gui" and kb_engine.gui_active:
                bg = COLOR_ACCENT_DIM
                border = COLOR_ACCENT
                txt_col = (255, 255, 255)
            elif is_pressed:
                bg = COLOR_ACTIVE_KEY
                border = COLOR_ACCENT
                txt_col = (255, 255, 255)
            else:
                bg = COLOR_CARD
                border = COLOR_BORDER
                txt_col = COLOR_TEXT_PRIMARY

            rect = pygame.Rect(x, y, w, h)
            pygame.draw.rect(self.screen, bg, rect, border_radius=6)
            pygame.draw.rect(self.screen, border, rect, width=1, border_radius=6)

            label = key.shifted_label if (kb_engine.shift_active or kb_engine.symbols_active) else key.label
            font = self.font_sm if len(label) > 3 else self.font_lg
            lbl_surf = font.render(label, True, txt_col)
            self.screen.blit(lbl_surf, lbl_surf.get_rect(center=rect.center))

        # 3. Footer Hint (Y: 448 to 480)
        footer_txt = self.font_sm.render("Dial: Move Caret Left/Right  |  Dial Press: Enter  |  Top Buttons: Esc / Tab / Undo", True, COLOR_TEXT_MUTED)
        self.screen.blit(footer_txt, (15, 455))

        pygame.display.flip()
