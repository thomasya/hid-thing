# Configuration Guide (`config.json`)

Car Thing HID reads `/var/lib/carthing-hid/config.json` on startup. Any omitted field safely falls back to its built-in default, so you only need to include what you want to customize.

---

## Applying Changes

After editing `config.json` on your PC, push it to the Car Thing and restart the service:

```powershell
adb push .\config.json /var/lib/carthing-hid/config.json
adb shell "sync && supervisorctl restart carthing-hid"
```

---

## Full Default `config.json`

```json
{
  "device_name": "Car Thing HID",
  "modes": {
    "vertical_touchpad": true,
    "horizontal_touchpad": true,
    "keyboard": true
  },
  "touchpad": {
    "sensitivity_x": 1.3,
    "sensitivity_y": 1.3,
    "deadzone_px": 1,
    "reverse_dial_scroll": false,
    "pinch_step_px": 18.0,
    "scroll_step_px": 20.0
  },
  "buttons": {
    "trackpad": {
      "preset1": { "label": "LCLK", "action": "mouse_left" },
      "preset2": { "label": "RCLK", "action": "mouse_right" },
      "preset3": { "label": "VOL-", "action": "vol_down" },
      "preset4": { "label": "VOL+", "action": "vol_up" },
      "side": { "label": "ESC", "action": "smart_esc_back" },
      "dial_press": { "action": "mouse_middle" }
    },
    "keyboard": {
      "preset1": { "label": "COPY", "action": "ctrl+c", "shift_label": "UNDO", "shift_action": "ctrl+z" },
      "preset2": { "label": "PASTE", "action": "ctrl+v", "shift_label": "REDO", "shift_action": "ctrl+y" },
      "preset3": { "label": "VOL-", "action": "vol_down" },
      "preset4": { "label": "VOL+", "action": "vol_up" },
      "side": { "label": "ESC", "action": "smart_esc_back" },
      "dial_press": { "action": "enter" }
    }
  }
}
```

---

## Field Reference

### `device_name`
Bluetooth device alias and HUD display name (default: `"Car Thing HID"`).

### `modes`
Set each mode to `true` or `false`. The **first** enabled mode is the startup mode, and pressing **Back** (or tapping the right-edge `BACK` pill) cycles only through enabled modes in the order listed.

- `"vertical_touchpad"` — Vertical trackpad (dial on top)
- `"horizontal_touchpad"` — Horizontal landscape trackpad
- `"keyboard"` — Horizontal QWERTY on-screen keyboard

### `touchpad`
| Key | Default | Description |
| :--- | :--- | :--- |
| `sensitivity_x` / `sensitivity_y` | `1.3` | Cursor speed multiplier on X / Y axes. |
| `deadzone_px` | `1` | Minimum finger movement in pixels before sending cursor motion. |
| `reverse_dial_scroll` | `false` | Set `true` to invert rotary dial scroll direction in trackpad modes. |
| `pinch_step_px` | `18.0` | Pinch distance (px) per `Ctrl + Scroll` zoom step (smaller = faster zoom). |
| `scroll_step_px` | `20.0` | 2-finger swipe distance (px) per scroll tick (smaller = faster scroll). |

### `buttons`
Configure `preset1`, `preset2`, `preset3`, `preset4`, `side` (5th side button), and `dial_press` separately for `trackpad` and `keyboard` modes:

- `label` — Text shown on the top HUD strip (up to 6 characters).
- `action` — Action triggered on press (see supported actions below).
- `shift_label` / `shift_action` *(keyboard mode, optional)* — Alternate label & action when `SHIFT` is active.

---

## Supported Button Actions

### 1. Mouse & Special Actions
- `mouse_left`, `mouse_right`, `mouse_middle` — **Holdable** mouse buttons (supports drag-to-select while moving trackpad).
- `smart_esc_back` — Automatically sends `ESC` on PC/Mac/Linux or Android system Back (`ac_back`) on phones.
- `none` — Disables the button.

### 2. Media & Consumer Control Actions
- **Audio / Playback:** `vol_up`, `vol_down`, `mute`, `play_pause`, `stop`, `next_track`, `prev_track`, `fast_forward`, `rewind`
- **Display / System:** `brightness_up`, `brightness_down`, `sleep`
- **Navigation / Apps (PC & Android):** `ac_home`, `ac_back`, `ac_forward`, `ac_refresh`, `ac_search`, `ac_bookmarks`, `browser`, `calculator`, `email`
- **Raw Consumer Usage ID:** `consumer:0xNNNN` (any hex usage ID from `0x0000` to `0x03FF`, e.g. `consumer:0x0223`).

### 3. Keyboard Keys & Chords (`mod+mod+key`)
Combine any modifiers with `+` and a key name (case-insensitive):

- **Modifiers:** `ctrl` (`lctrl`), `shift` (`lshift`), `alt` (`lalt`), `win` / `gui` / `cmd` / `meta` (`lwin`), plus right-side `rctrl`, `rshift`, `ralt` (`altgr`), `rwin` (`rgui`, `rcmd`).
- **Letters & Digits:** `a`–`z`, `0`–`9`
- **Navigation & Editing:** `enter` (`return`), `esc` (`escape`), `tab`, `space`, `backspace` (`bs`, `del`), `delete`, `insert` (`ins`), `home`, `end`, `pageup` (`pgup`), `pagedown` (`pgdn`), `up`, `down`, `left`, `right`, `capslock`, `printscreen` (`prtsc`), `scrolllock`, `pause`, `menu` (`apps`)
- **Function Keys:** `f1`–`f24` (great for OBS / macro hotkeys!)
- **Symbols:** `minus` (`-`), `equal` (`=`), `leftbrace` (`[`), `rightbrace` (`]`), `backslash` (`\`), `semicolon` (`;`), `apostrophe` (`'`), `grave` (`tilde`, `` ` ``), `comma` (`,`), `dot` (`period`, `.`), `slash` (`/`)
- **Numpad:** `numlock`, `kp0`–`kp9`, `kp_enter`, `kp_plus`, `kp_minus`, `kp_multiply`, `kp_divide`, `kp_dot`
- **Raw HID Keycode:** `key:0xNN` (any USB HID Keyboard Usage ID `0x00`–`0xE7`, e.g. `ctrl+shift+key:0x68`).

---

## Example Snippets

### Trackpad-Only Mode (Disable Keyboard)
```json
{
  "modes": {
    "vertical_touchpad": true,
    "horizontal_touchpad": true,
    "keyboard": false
  }
}
```

### Media & Macro Deck Presets (Trackpad Mode)
```json
{
  "buttons": {
    "trackpad": {
      "preset1": { "label": "PLAY", "action": "play_pause" },
      "preset2": { "label": "NEXT", "action": "next_track" },
      "preset3": { "label": "MUTE", "action": "mute" },
      "preset4": { "label": "SHOT", "action": "win+shift+s" },
      "side": { "label": "HOME", "action": "ac_home" }
    }
  }
}
```
