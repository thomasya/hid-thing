(() => {
  const MODE_VERTICAL = "vertical_dial_top";
  const MODE_HORIZONTAL = "horizontal_touchpad";
  const MODE_KEYBOARD = "horizontal";
  const MODE_BT_MENU = "bt_menu";

  const NEXT_MODE_COMPACT = {
    [MODE_VERTICAL]: "V-PAD",
    [MODE_HORIZONTAL]: "H-PAD",
    [MODE_KEYBOARD]: "KEYBD",
  };

  const params = new URLSearchParams(window.location.search);
  const wsUrl = params.get("ws") || "ws://127.0.0.1:8766";

  const $ = (id) => document.getElementById(id);

  let ws = null;
  let reconnectTimer = null;
  let kbdLayout = [];
  let rafId = null;
  let pendingFullRender = false;
  let state = {
    version: "v0.0.9",
    active: true,
    evdev_enabled: true,
    ignore_back_btn: true,
    mode: MODE_VERTICAL,
    enabled_modes: [MODE_VERTICAL, MODE_HORIZONTAL, MODE_KEYBOARD],
    button_cfg: {},
    connected: false,
    device_name: "Car Thing HID",
    host_name: "",
    action_text: "",
    touch_active: false,
    touch_pos: null,
    touch_pos2: null,
    left_click: false,
    btn_flash: null,
    btn_held: null,
    kbd_state: { shift: false, shift_locked: false, symbols: false, ctrl: false, alt: false, gui: false, pressed: null },
    bt_devices: [],
  };

  function sendCmd(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }

  function btnLabel(cfg, key, fallback, useShift = false) {
    const entry = (cfg && cfg[key]) || {};
    if (useShift && entry.shift_label) return String(entry.shift_label).slice(0, 6);
    return String(entry.label || fallback).slice(0, 6);
  }

  function nextModeLabel() {
    const modes = state.enabled_modes || [];
    if (modes.length <= 1) return null;
    const idx = Math.max(0, modes.indexOf(state.mode));
    const nxt = modes[(idx + 1) % modes.length];
    return NEXT_MODE_COMPACT[nxt] || nxt.toUpperCase().slice(0, 6);
  }

  function renderTopBar() {
    const isKbd = state.mode === MODE_KEYBOARD;
    const cfg = (state.button_cfg && state.button_cfg[isKbd ? "keyboard" : "trackpad"]) || {};
    const shift = Boolean(state.kbd_state && state.kbd_state.shift);
    const labels = isKbd
      ? [
          btnLabel(cfg, "preset1", shift ? "UNDO" : "COPY", shift),
          btnLabel(cfg, "preset2", shift ? "REDO" : "PASTE", shift),
          btnLabel(cfg, "preset3", "VOL-", shift),
          btnLabel(cfg, "preset4", "VOL+", shift),
          btnLabel(cfg, "side", "ESC", shift),
        ]
      : [
          btnLabel(cfg, "preset1", "LCLK"),
          btnLabel(cfg, "preset2", "RCLK"),
          btnLabel(cfg, "preset3", "VOL-"),
          btnLabel(cfg, "preset4", "VOL+"),
          btnLabel(cfg, "side", "ESC"),
        ];

    const activeBtn = state.btn_held != null ? state.btn_held : state.btn_flash;
    for (let i = 1; i <= 5; i++) {
      const el = $(`btnP${i}`);
      el.textContent = labels[i - 1];
      el.classList.remove("active", "active-blue");
      if (activeBtn === i) {
        el.classList.add(!isKbd && i === 1 ? "active-blue" : "active");
      }
    }
  }

  function renderRightBar() {
    const isKbd = state.mode === MODE_KEYBOARD;
    const activeBtn = state.btn_held != null ? state.btn_held : state.btn_flash;
    $("dialLabel").textContent = isKbd ? "DIAL: ←/→ • ENTER" : "DIAL: SCROLL / MID";
    $("dialIndicator").classList.toggle("active", activeBtn === 6);

    const nextLbl = nextModeLabel();
    const backPill = $("backPill");
    if (nextLbl) {
      backPill.classList.remove("hidden");
      const prefix = state.ignore_back_btn ? "MODE" : "BACK";
      $("backLabel").textContent = `${prefix}: ${nextLbl}`;
      backPill.classList.toggle("active", activeBtn === 7);
    } else {
      backPill.classList.add("hidden");
    }
  }

  function renderTouchDots() {
    const wm = $("trackpadWatermark");
    wm.classList.toggle("hidden", Boolean(state.touch_active || state.left_click));

    const dot1 = $("touchDot1");
    const dot2 = $("touchDot2");
    const multi = Boolean(state.touch_active && state.touch_pos2);
    if (state.touch_active && state.touch_pos) {
      const [rx, ry] = state.touch_pos;
      const tx = Math.max(24, Math.min(702 - 24, ry - 10));
      const ty = Math.max(24, Math.min(400 - 24, 479 - rx - 32));
      dot1.style.transform = `translate3d(${tx}px, ${ty}px, 0)`;
      dot1.classList.remove("hidden", "click", "multi");
      if (multi) dot1.classList.add("multi");
      else if (state.left_click) dot1.classList.add("click");
    } else if (state.left_click) {
      dot1.style.transform = "translate3d(351px, 200px, 0)";
      dot1.classList.remove("hidden", "multi");
      dot1.classList.add("click");
    } else {
      dot1.classList.add("hidden");
    }

    if (multi) {
      const [rx2, ry2] = state.touch_pos2;
      const tx2 = Math.max(24, Math.min(702 - 24, ry2 - 10));
      const ty2 = Math.max(24, Math.min(400 - 24, 479 - rx2 - 32));
      dot2.style.transform = `translate3d(${tx2}px, ${ty2}px, 0)`;
      dot2.classList.remove("hidden");
      dot2.classList.add("multi");
    } else {
      dot2.classList.add("hidden");
    }
  }

  function renderTrackpad() {
    const vertical = state.mode === MODE_VERTICAL;
    const pad = $("trackpadCanvas");
    pad.classList.toggle("connected", Boolean(state.connected));

    const wm = $("trackpadWatermark");
    wm.classList.toggle("vertical", vertical);

    const title = $("wmTitle");
    if (state.connected) {
      title.classList.remove("waiting");
      title.textContent = vertical ? "Vertical Trackpad" : "Horizontal Trackpad";
      $("wmLine1").textContent = "1-Finger: Move  •  Tap Click";
      $("wmLine2").textContent = "2-Finger: Scroll  •  Tap Right-Click";
      $("wmLine3").textContent = "2-Finger Pinch: Zoom";
      $("wmLine2").classList.remove("hidden");
      $("wmLine3").classList.remove("hidden");
    } else {
      title.classList.add("waiting");
      title.textContent = state.device_name || "Car Thing HID";
      $("wmLine1").textContent = "Pair in Settings → Bluetooth";
      $("wmLine2").classList.add("hidden");
      $("wmLine3").classList.add("hidden");
    }

    renderTouchDots();
  }

  function renderKeyboard() {
    const grid = $("kbdGrid");
    if (!kbdLayout.length) return;
    const ks = state.kbd_state || {};
    const showSym = Boolean(ks.symbols);
    const showShift = Boolean(ks.shift);
    const shiftLocked = Boolean(ks.shift_locked);
    const pressedIdx = ks.pressed;

    // Build DOM once per layout receipt, then update classes/labels in-place for 60fps
    if (grid.childElementCount === 0) {
      kbdLayout.forEach((k, idx) => {
        if (k.footer_btn) return;
        const [x, y, w, h] = k.rect;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "kbd-key";
        btn.dataset.idx = String(idx);
        btn.style.left = `${x}px`;
        btn.style.top = `${y - 24}px`;
        btn.style.width = `${w}px`;
        btn.style.height = `${h}px`;
        if (h <= 46) btn.classList.add("arrow-key");

        btn.addEventListener("pointerdown", (ev) => {
          ev.preventDefault();
          if (state.evdev_enabled && ev.pointerType === "touch") return;
          const px = x + Math.floor(w / 2);
          const py = y + Math.floor(h / 2);
          sendCmd({ cmd: "input_touch", raw_x: 479 - py, raw_y: px, down: true, slot: 0 });
        });
        btn.addEventListener("pointerup", (ev) => {
          ev.preventDefault();
          if (state.evdev_enabled && ev.pointerType === "touch") return;
          sendCmd({ cmd: "input_touch", down: false, slot: 0 });
        });
        grid.appendChild(btn);
      });
    }

    for (const el of grid.children) {
      const idx = Number(el.dataset.idx);
      const k = kbdLayout[idx];
      if (!k) continue;
      let lbl = showSym && k.sym ? k.sym : k.label;
      if (!showSym && lbl.length === 1 && /[a-zA-Z]/.test(lbl)) {
        lbl = showShift ? lbl.toUpperCase() : lbl.toLowerCase();
      }
      el.textContent = lbl;
      el.classList.toggle("small-lbl", lbl.length > 3);
      el.classList.toggle("med-lbl", lbl.length > 1 && lbl.length <= 3);

      const act = k.action;
      const toggled =
        (act === "toggle_shift" && showShift) ||
        (act === "toggle_sym" && showSym) ||
        (act === "toggle_ctrl" && Boolean(ks.ctrl)) ||
        (act === "toggle_alt" && Boolean(ks.alt)) ||
        (act === "toggle_gui" && Boolean(ks.gui));

      el.classList.toggle("pressed", idx === pressedIdx);
      el.classList.toggle("shift-locked", act === "toggle_shift" && shiftLocked);
      el.classList.toggle("toggled", toggled && !(act === "toggle_shift" && shiftLocked));
    }
  }

  function renderBtMenu() {
    const note = $("btHeaderNote");
    note.textContent = state.action_text || `Discoverable as ${state.device_name || "Car Thing HID"}`;
    note.classList.toggle("highlight", Boolean(state.action_text));

    const list = $("btDeviceList");
    list.innerHTML = "";
    const devices = (state.bt_devices || []).slice(0, 4);

    if (!devices.length) {
      const empty = document.createElement("div");
      empty.className = "bt-empty";
      empty.innerHTML = `<h3>No Paired Devices</h3><p>Pair '${state.device_name || "Car Thing HID"}' in your PC or Phone Bluetooth settings</p>`;
      list.appendChild(empty);
      return;
    }

    for (const dev of devices) {
      const card = document.createElement("div");
      card.className = `bt-card ${dev.connected ? "connected" : ""}`;

      const badge = document.createElement("div");
      badge.className = `bt-badge ${dev.is_phone ? "phone" : ""}`;
      badge.textContent = dev.is_phone ? "PHONE" : "PC";

      const info = document.createElement("div");
      info.className = "bt-info";
      const name = document.createElement("div");
      name.className = "bt-name";
      name.textContent = dev.name || dev.mac;
      const sub = document.createElement("div");
      sub.className = `bt-sub ${dev.connected ? "connected" : ""}`;
      sub.textContent = `${dev.mac}  •  ${dev.connected ? "Connected" : "Paired"}`;
      info.append(name, sub);

      const actions = document.createElement("div");
      actions.className = "bt-card-actions";

      const connBtn = document.createElement("button");
      connBtn.type = "button";
      connBtn.className = `card-btn ${dev.connected ? "card-btn-disconnect" : "card-btn-connect"}`;
      connBtn.textContent = dev.connected ? "Disconnect" : "Connect";
      connBtn.addEventListener("pointerup", (ev) => {
        if (state.evdev_enabled && ev.pointerType === "touch") return;
        if (dev.connected) sendCmd({ cmd: "bt_disconnect" });
        else sendCmd({ cmd: "bt_connect", mac: dev.mac });
      });

      const forgetBtn = document.createElement("button");
      forgetBtn.type = "button";
      forgetBtn.className = "card-btn card-btn-forget";
      forgetBtn.textContent = "Forget";
      forgetBtn.addEventListener("pointerup", (ev) => {
        if (state.evdev_enabled && ev.pointerType === "touch") return;
        sendCmd({ cmd: "bt_forget", mac: dev.mac });
      });

      actions.append(connBtn, forgetBtn);
      card.append(badge, info, actions);
      list.appendChild(card);
    }
  }

  function render() {
    const isBtMenu = state.mode === MODE_BT_MENU;
    const isKbd = state.mode === MODE_KEYBOARD;

    $("topBar").classList.toggle("hidden", isBtMenu);
    $("mainRow").classList.toggle("hidden", isBtMenu);
    $("btMenuView").classList.toggle("hidden", !isBtMenu);
    $("btFooterActions").classList.toggle("hidden", !isBtMenu);
    $("btnBtDevices").classList.toggle("hidden", isBtMenu);
    $("btnBtDevices").classList.toggle("active", isBtMenu);

    if (isBtMenu) {
      renderBtMenu();
    } else {
      $("trackpadView").classList.toggle("hidden", isKbd);
      $("keyboardView").classList.toggle("hidden", !isKbd);
      renderTopBar();
      renderRightBar();
      if (isKbd) renderKeyboard();
      else renderTrackpad();
    }

    // Shared Bottom Bar
    const connected = Boolean(state.connected);
    $("btDot").classList.toggle("connected", connected);
    const statusText = $("btStatusText");
    statusText.classList.toggle("connected", connected);
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      statusText.textContent = "Connecting to Car Thing HID daemon…";
    } else if (connected) {
      statusText.textContent = state.host_name ? `BT Connected  •  ${state.host_name}` : "BT Connected";
    } else {
      statusText.textContent = `Waiting for BT  •  ${state.device_name || "Car Thing HID"}`;
    }
    $("appVersion").textContent = state.version || "v0.0.9";
  }

  function connectWebSocket() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    try {
      ws = new WebSocket(wsUrl);
    } catch (err) {
      reconnectTimer = setTimeout(connectWebSocket, 1500);
      return;
    }

    ws.addEventListener("open", () => {
      if (!document.hidden) sendCmd({ cmd: "resume" });
      render();
    });

    function scheduleRender(touchOnly) {
      if (!touchOnly) pendingFullRender = true;
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        if (pendingFullRender) {
          pendingFullRender = false;
          render();
        } else if (state.mode === MODE_VERTICAL || state.mode === MODE_HORIZONTAL) {
          renderTouchDots();
        }
      });
    }

    ws.addEventListener("message", (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "state") {
          const prev = state;
          const hasLayout = Array.isArray(msg.kbd_keys) && msg.kbd_keys.length > 0;
          if (hasLayout) {
            kbdLayout = msg.kbd_keys;
          }
          const touchOnly =
            !hasLayout &&
            msg.mode === prev.mode &&
            msg.connected === prev.connected &&
            msg.host_name === prev.host_name &&
            msg.action_text === prev.action_text &&
            msg.btn_flash === prev.btn_flash &&
            msg.btn_held === prev.btn_held &&
            msg.left_click === prev.left_click &&
            (msg.mode === MODE_VERTICAL || msg.mode === MODE_HORIZONTAL);
          state = Object.assign({}, state, msg);
          scheduleRender(touchOnly);
        }
      } catch (err) {
        // ignore malformed frames
      }
    });

    ws.addEventListener("close", () => {
      render();
      reconnectTimer = setTimeout(connectWebSocket, 1500);
    });

    ws.addEventListener("error", () => {
      try {
        ws.close();
      } catch (err) {
        // ignore
      }
    });
  }

  function wireInteractions() {
    // Top bezel button clicks (works in browser preview / --no-evdev mode)
    document.querySelectorAll(".bezel-btn").forEach((btn) => {
      const id = Number(btn.dataset.btnId);
      btn.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        sendCmd({ cmd: "input_button", id, down: true });
      });
      btn.addEventListener("pointerup", (ev) => {
        ev.preventDefault();
        sendCmd({ cmd: "input_button", id, down: false });
      });
    });

    // Use pointerup (checking pointerType) so on-device touches handled natively by evdev
    // never double-fire alongside DOM clicks, while PC browser preview mouse clicks work normally.
    const onDesktopTap = (el, fn) => {
      el.addEventListener("pointerup", (ev) => {
        if (state.evdev_enabled && ev.pointerType === "touch") return;
        fn();
      });
    };

    onDesktopTap($("backPill"), () => sendCmd({ cmd: "toggle_mode" }));
    onDesktopTap($("btnBtDevices"), () => {
      if (state.mode === MODE_BT_MENU) sendCmd({ cmd: "toggle_mode" });
      else sendCmd({ cmd: "set_mode", mode: MODE_BT_MENU });
    });
    onDesktopTap($("btnBtRefresh"), () => sendCmd({ cmd: "bt_list" }));
    onDesktopTap($("btnBtDone"), () => sendCmd({ cmd: "toggle_mode" }));

    // Trackpad pointer forwarding (for browser preview / --no-evdev hosts)
    const pad = $("trackpadCanvas");
    const activePointers = new Map();

    const toRawCoords = (ev) => {
      const hudRect = $("app").getBoundingClientRect();
      const px = Math.round(((ev.clientX - hudRect.left) / hudRect.width) * 800);
      const py = Math.round(((ev.clientY - hudRect.top) / hudRect.height) * 480);
      return {
        raw_x: Math.max(0, Math.min(479, 479 - py)),
        raw_y: Math.max(0, Math.min(799, px)),
      };
    };

    pad.addEventListener("pointerdown", (ev) => {
      ev.preventDefault();
      if (state.evdev_enabled && ev.pointerType === "touch") return;
      pad.setPointerCapture(ev.pointerId);
      const slot = activePointers.size === 0 ? 0 : 1;
      activePointers.set(ev.pointerId, slot);
      const { raw_x, raw_y } = toRawCoords(ev);
      sendCmd({ cmd: "input_touch", raw_x, raw_y, down: true, slot });
    });

    pad.addEventListener("pointermove", (ev) => {
      if (!activePointers.has(ev.pointerId)) return;
      ev.preventDefault();
      const slot = activePointers.get(ev.pointerId);
      const { raw_x, raw_y } = toRawCoords(ev);
      sendCmd({ cmd: "input_touch", raw_x, raw_y, down: true, slot });
    });

    const releasePointer = (ev) => {
      if (!activePointers.has(ev.pointerId)) return;
      const slot = activePointers.get(ev.pointerId);
      activePointers.delete(ev.pointerId);
      sendCmd({ cmd: "input_touch", down: false, slot });
    };
    pad.addEventListener("pointerup", releasePointer);
    pad.addEventListener("pointercancel", releasePointer);

    // Mouse wheel / DeskThing dial scroll forwarding
    window.addEventListener(
      "wheel",
      (ev) => {
        if (Math.abs(ev.deltaY) < 1 && Math.abs(ev.deltaX) < 1) return;
        const delta = (ev.deltaY || ev.deltaX) > 0 ? 1 : -1;
        sendCmd({ cmd: "input_dial", delta });
      },
      { passive: true }
    );

    // Pause daemon input capture when DeskThing switches to another app; resume on focus
    document.addEventListener("visibilitychange", () => {
      sendCmd({ cmd: document.hidden ? "pause" : "resume" });
    });
    window.addEventListener("pagehide", () => sendCmd({ cmd: "pause" }));
  }

  wireInteractions();
  render();
  connectWebSocket();
})();
