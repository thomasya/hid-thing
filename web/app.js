/* Zero-dependency WebUSB ADB client tailored for Spotify Car Thing (Linux 4.9 adbd) */

const ADB_CNXN = 0x4e584e43; // "CNXN"
const ADB_OPEN = 0x4e45504f; // "OPEN"
const ADB_OKAY = 0x59414b4f; // "OKAY"
const ADB_CLSE = 0x45534c43; // "CLSE"
const ADB_WRTE = 0x45545257; // "WRTE"
const ADB_VERSION = 0x01000000;

class MiniWebAdb {
  constructor(usbDevice) {
    this.usb = usbDevice;
    this.ifaceNum = null;
    this.epIn = null;
    this.epOut = null;
    this.maxData = 4096;
    this.nextLocalId = 1;
    this.banner = "";
    this._queue = Promise.resolve();
  }

  get serial() {
    return this.usb.serialNumber || this.usb.productName || "Car Thing";
  }

  static async requestDevice() {
    return await navigator.usb.requestDevice({
      filters: [{ classCode: 0xff, subclassCode: 0x42, protocolCode: 0x01 }],
    });
  }

  static async getAuthorizedDevices() {
    const devs = await navigator.usb.getDevices();
    return devs.filter((d) =>
      d.configurations.some((c) =>
        c.interfaces.some((i) =>
          i.alternates.some((a) => a.interfaceClass === 0xff && a.interfaceSubclass === 0x42 && a.interfaceProtocol === 0x01)
        )
      )
    );
  }

  async connect() {
    if (!this.usb.opened) await this.usb.open();
    if (!this.usb.configuration) await this.usb.selectConfiguration(1);
    const adbIface = this.usb.configuration.interfaces.find((i) =>
      i.alternates.some((a) => a.interfaceClass === 0xff && a.interfaceSubclass === 0x42 && a.interfaceProtocol === 0x01)
    );
    if (!adbIface) throw new Error("ADB USB interface (0xFF/0x42/0x01) not found on device.");
    this.ifaceNum = adbIface.interfaceNumber;
    await this.usb.claimInterface(this.ifaceNum);
    const alt = adbIface.alternates.find(
      (a) => a.interfaceClass === 0xff && a.interfaceSubclass === 0x42 && a.interfaceProtocol === 0x01
    );
    this.epOut = alt.endpoints.find((e) => e.direction === "out");
    this.epIn = alt.endpoints.find((e) => e.direction === "in");

    await this._sendPacket(ADB_CNXN, ADB_VERSION, 4096, new TextEncoder().encode("host::\0"));
    const resp = await this._readPacket(6000);
    if (resp.cmd !== ADB_CNXN) {
      throw new Error(`Unexpected ADB handshake reply: 0x${resp.cmd.toString(16)}`);
    }
    this.maxData = Math.min(4096, resp.arg1 || 4096);
    this.banner = new TextDecoder().decode(resp.payload).replace(/\0+$/, "");
  }

  async _sendPacket(cmd, arg0, arg1, payloadBytes = new Uint8Array(0)) {
    const payload = payloadBytes instanceof Uint8Array ? payloadBytes : new Uint8Array(payloadBytes);
    let csum = 0;
    for (let i = 0; i < payload.length; i++) csum = (csum + payload[i]) >>> 0;
    const hdr = new ArrayBuffer(24);
    const dv = new DataView(hdr);
    dv.setUint32(0, cmd, true);
    dv.setUint32(4, arg0, true);
    dv.setUint32(8, arg1, true);
    dv.setUint32(12, payload.length, true);
    dv.setUint32(16, csum, true);
    dv.setUint32(20, (cmd ^ 0xffffffff) >>> 0, true);

    await this.usb.transferOut(this.epOut.endpointNumber, hdr);
    if (payload.length > 0) {
      const buf = payload.buffer.slice(payload.byteOffset, payload.byteOffset + payload.byteLength);
      await this.usb.transferOut(this.epOut.endpointNumber, buf);
      if (payload.length % this.epOut.packetSize === 0) {
        await this.usb.transferOut(this.epOut.endpointNumber, new ArrayBuffer(0));
      }
    }
  }

  async _readExact(length, timeoutMs = 15000) {
    const out = new Uint8Array(length);
    let offset = 0;
    while (offset < length) {
      const res = await Promise.race([
        this.usb.transferIn(this.epIn.endpointNumber, Math.max(this.epIn.packetSize, length - offset)),
        new Promise((_, reject) => setTimeout(() => reject(new Error("USB read timed out")), timeoutMs)),
      ]);
      if (!res.data || res.data.byteLength === 0) continue;
      const chunk = new Uint8Array(res.data.buffer, res.data.byteOffset, res.data.byteLength);
      const take = Math.min(chunk.length, length - offset);
      out.set(chunk.subarray(0, take), offset);
      offset += take;
    }
    return out;
  }

  async _readPacket(timeoutMs = 15000) {
    while (true) {
      const res = await Promise.race([
        this.usb.transferIn(this.epIn.endpointNumber, this.epIn.packetSize),
        new Promise((_, reject) => setTimeout(() => reject(new Error("ADB reply timed out")), timeoutMs)),
      ]);
      if (!res.data || res.data.byteLength !== 24) continue;
      const dv = new DataView(res.data.buffer, res.data.byteOffset, 24);
      const cmd = dv.getUint32(0, true);
      const arg0 = dv.getUint32(4, true);
      const arg1 = dv.getUint32(8, true);
      const dataLen = dv.getUint32(12, true);
      const magic = dv.getUint32(20, true);
      if (magic !== ((cmd ^ 0xffffffff) >>> 0)) continue;
      const payload = dataLen > 0 ? await this._readExact(dataLen, timeoutMs) : new Uint8Array(0);
      return { cmd, arg0, arg1, payload };
    }
  }

  shell(cmd) {
    // Serialize shell commands cleanly over the single USB bulk pair
    const task = this._queue.then(() => this._runShell(cmd));
    this._queue = task.catch(() => {});
    return task;
  }

  async _runShell(cmd) {
    const localId = this.nextLocalId++;
    let remoteId = 0;
    const chunks = [];
    await this._sendPacket(ADB_OPEN, localId, 0, new TextEncoder().encode(`shell:${cmd}\0`));

    while (true) {
      const pkt = await this._readPacket(20000);
      if (pkt.cmd === ADB_OKAY && pkt.arg1 === localId) {
        remoteId = pkt.arg0;
      } else if (pkt.cmd === ADB_WRTE && pkt.arg1 === localId) {
        remoteId = pkt.arg0;
        if (pkt.payload.length > 0) chunks.push(pkt.payload);
        await this._sendPacket(ADB_OKAY, localId, remoteId);
      } else if (pkt.cmd === ADB_CLSE && pkt.arg1 === localId) {
        remoteId = pkt.arg0 || remoteId;
        await this._sendPacket(ADB_CLSE, localId, remoteId);
        break;
      }
    }

    const total = chunks.reduce((s, c) => s + c.length, 0);
    const merged = new Uint8Array(total);
    let off = 0;
    for (const c of chunks) {
      merged.set(c, off);
      off += c.length;
    }
    return new TextDecoder().decode(merged);
  }

  async close() {
    try {
      if (this.ifaceNum !== null) await this.usb.releaseInterface(this.ifaceNum);
    } catch {
      // ignore
    }
    try {
      if (this.usb.opened) await this.usb.close();
    } catch {
      // ignore
    }
  }
}

const DEFAULT_CONFIG = {
  device_name: "Car Thing HID",
  modes: {
    vertical_touchpad: true,
    horizontal_touchpad: true,
    keyboard: true,
  },
  touchpad: {
    sensitivity_x: 1.3,
    sensitivity_y: 1.3,
    deadzone_px: 1,
    reverse_dial_scroll: false,
    pinch_step_px: 18.0,
    scroll_step_px: 20.0,
  },
  buttons: {
    trackpad: {
      preset1: { label: "LCLK", action: "mouse_left" },
      preset2: { label: "RCLK", action: "mouse_right" },
      preset3: { label: "VOL-", action: "vol_down" },
      preset4: { label: "VOL+", action: "vol_up" },
      side: { label: "ESC", action: "smart_esc_back" },
      dial_press: { action: "mouse_middle" },
    },
    keyboard: {
      preset1: { label: "COPY", action: "ctrl+c", shift_label: "UNDO", shift_action: "ctrl+z" },
      preset2: { label: "PASTE", action: "ctrl+v", shift_label: "REDO", shift_action: "ctrl+y" },
      preset3: { label: "VOL-", action: "vol_down" },
      preset4: { label: "VOL+", action: "vol_up" },
      side: { label: "ESC", action: "smart_esc_back" },
      dial_press: { action: "enter" },
    },
  },
};

const ACTION_SUGGESTIONS = [
  "mouse_left",
  "mouse_right",
  "mouse_middle",
  "smart_esc_back",
  "vol_up",
  "vol_down",
  "mute",
  "play_pause",
  "next_track",
  "prev_track",
  "stop",
  "brightness_up",
  "brightness_down",
  "ac_home",
  "ac_back",
  "ac_forward",
  "ac_refresh",
  "ac_search",
  "esc",
  "enter",
  "tab",
  "space",
  "backspace",
  "delete",
  "ctrl+c",
  "ctrl+v",
  "ctrl+x",
  "ctrl+z",
  "ctrl+y",
  "ctrl+a",
  "ctrl+s",
  "ctrl+w",
  "ctrl+shift+t",
  "alt+tab",
  "win+d",
  "win+shift+s",
  "printscreen",
  "f13",
  "f14",
  "f15",
  "f16",
  "none",
];

const BUTTON_SLOTS = [
  { key: "preset1", title: "Preset 1", hasLabel: true },
  { key: "preset2", title: "Preset 2", hasLabel: true },
  { key: "preset3", title: "Preset 3", hasLabel: true },
  { key: "preset4", title: "Preset 4", hasLabel: true },
  { key: "side", title: "5th Side Button", hasLabel: true },
  { key: "dial_press", title: "Dial Press", hasLabel: false },
];

const SUPERVISOR_CONF = `[program:carthing-hid]
command=/usr/bin/python3 /var/lib/carthing-hid/run_hid.py --standalone
directory=/var/lib/carthing-hid
environment=CARTHING_STANDALONE="1",XDG_RUNTIME_DIR="/run/wayland/"
autostart=true
autorestart=true
startsecs=2
priority=95
redirect_stderr=true
stdout_logfile=/var/log/carthing-hid.log
stdout_logfile_maxbytes=500KB
stdout_logfile_backups=1
`;

const INSTALL_SUP_SCRIPT = `#!/bin/sh
set -e
mount -o remount,rw /
mkdir -p /etc/supervisor.d
cp /tmp/carthing-hid.conf /etc/supervisor.d/carthing-hid.conf
sync
mount -o remount,ro /

OTHER=""
if grep -q "mmcblk0p14" /proc/cmdline; then
    OTHER="/dev/mmcblk0p15"
elif grep -q "mmcblk0p15" /proc/cmdline; then
    OTHER="/dev/mmcblk0p14"
fi
if [ -n "$OTHER" ] && [ -b "$OTHER" ]; then
    mkdir -p /tmp/other_root
    if mount -t ext4 "$OTHER" /tmp/other_root 2>/dev/null; then
        mkdir -p /tmp/other_root/etc/supervisor.d
        cp /tmp/carthing-hid.conf /tmp/other_root/etc/supervisor.d/carthing-hid.conf
        sync
        umount /tmp/other_root
    fi
    rmdir /tmp/other_root 2>/dev/null || true
fi
rm -f /tmp/carthing-hid.conf /tmp/remove_spotify.sh /tmp/install_sup.sh
`;

let adb = null;
let currentDevice = null;
let activeTab = "trackpad";
let config = structuredClone(DEFAULT_CONFIG);
let busy = false;

const $ = (id) => document.getElementById(id);

function log(msg) {
  const el = $("logOutput");
  const ts = new Date().toLocaleTimeString([], { hour12: false });
  el.textContent += `\n[${ts}] ${msg}`;
  el.scrollTop = el.scrollHeight;
}

function setProgress(pct) {
  const wrap = $("progressWrap");
  const bar = $("progressBar");
  if (pct === null) {
    wrap.classList.add("hidden");
    bar.style.width = "0%";
  } else {
    wrap.classList.remove("hidden");
    bar.style.width = `${Math.max(0, Math.min(100, pct))}%`;
  }
}

function updateDeviceButtons() {
  const connected = Boolean(adb);
  $("connDot").classList.toggle("connected", connected);
  $("deviceStatus").classList.toggle("connected", connected);
  $("deviceStatus").textContent = connected
    ? `Connected (${currentDevice?.serial || "Car Thing"})`
    : "Not connected";
  $("btnConnect").classList.toggle("hidden", connected);
  $("btnDisconnect").classList.toggle("hidden", !connected);

  for (const id of [
    "btnInstall",
    "btnPushConfig",
    "btnLoadDeviceConfig",
    "btnRemoveSpotify",
    "btnRestoreDeskThing",
    "btnReboot",
  ]) {
    $(id).disabled = !connected || busy;
  }
}

async function runShell(cmd) {
  if (!adb) throw new Error("Not connected");
  return await adb.shell(cmd);
}

async function pushFile(remotePath, contentBytes, mode = 0o644) {
  const bytes = contentBytes instanceof Uint8Array ? contentBytes : new TextEncoder().encode(contentBytes);
  const parentDir = remotePath.substring(0, remotePath.lastIndexOf("/"));
  if (parentDir) {
    await runShell(`mkdir -p '${parentDir}'`);
  }
  // Reliable chunked base64 transfer over shell (works cleanly on Car Thing BusyBox)
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  const b64 = btoa(binary);
  await runShell(`rm -f '${remotePath}.b64'`);
  const chunkSize = 2048;
  for (let i = 0; i < b64.length; i += chunkSize) {
    const chunk = b64.slice(i, i + chunkSize);
    await runShell(`printf '%s' '${chunk}' >> '${remotePath}.b64'`);
  }
  await runShell(`base64 -d '${remotePath}.b64' > '${remotePath}' && rm -f '${remotePath}.b64'`);
  if (mode & 0o111) {
    await runShell(`chmod +x '${remotePath}'`);
  }
}

async function connectWithUsbDevice(usbDevice) {
  const client = new MiniWebAdb(usbDevice);
  log(`Opening USB interface for ${client.serial}...`);
  await client.connect();
  adb = client;
  currentDevice = client;
  log(`Connected to Car Thing (${client.serial})!`);
  updateDeviceButtons();
  await loadConfigFromDevice(true);
}

async function connectDevice() {
  if (!("usb" in navigator)) {
    log("[!] WebUSB is not supported in this browser. Use Chrome, Edge, or Brave.");
    return;
  }
  try {
    log("Requesting Car Thing USB device...");
    const usbDevice = await MiniWebAdb.requestDevice();
    if (!usbDevice) {
      log("Device selection cancelled.");
      return;
    }
    await connectWithUsbDevice(usbDevice);
  } catch (err) {
    log(`[!] Connection failed: ${err.message || err}`);
    if (String(err).includes("claimInterface") || String(err).includes("Unable to claim")) {
      log("    Tip (Windows): Run 'adb kill-server' in PowerShell or close other tabs using the Car Thing.");
    }
  }
}

async function disconnectDevice() {
  if (adb) {
    try {
      await adb.close();
    } catch {
      // ignore close errors
    }
  }
  adb = null;
  currentDevice = null;
  updateDeviceButtons();
  log("Disconnected from Car Thing.");
}

async function loadConfigFromDevice(silent = false) {
  if (!adb) return;
  try {
    const out = await runShell("cat /var/lib/carthing-hid/config.json 2>/dev/null || true");
    const trimmed = out.trim();
    if (!trimmed) {
      if (!silent) log("No config.json found on device yet; keeping editor values.");
      return;
    }
    const parsed = JSON.parse(trimmed);
    config = deepMerge(DEFAULT_CONFIG, parsed);
    syncEditorFromConfig();
    log("Loaded /var/lib/carthing-hid/config.json from Car Thing.");
  } catch (err) {
    if (!silent) log(`[!] Could not read device config.json: ${err.message || err}`);
  }
}

async function fetchPayloadManifest() {
  const res = await fetch("./payload/manifest.json", { cache: "no-store" });
  if (!res.ok) {
    throw new Error(
      "Release payload manifest not found. Open the hosted GitHub Pages site (or build _site with payload/)."
    );
  }
  return await res.json();
}

async function installStandalone() {
  if (!adb || busy) return;
  busy = true;
  updateDeviceButtons();
  setProgress(5);
  try {
    log("Fetching Car Thing HID payload manifest...");
    const manifest = await fetchPayloadManifest();
    const files = manifest.files || [];
    log(`Pushing ${files.length} package files + config.json to /var/lib/carthing-hid/...`);

    await runShell("rm -rf /var/lib/carthing-hid/carthing_hid /var/lib/carthing-hid/hid_ui.py && mkdir -p /var/lib/carthing-hid");

    let done = 0;
    for (const entry of files) {
      const resp = await fetch(`./payload/${entry.src}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`Failed to fetch ${entry.src}`);
      const buf = new Uint8Array(await resp.arrayBuffer());
      await pushFile(entry.dest, buf, entry.exec ? 0o755 : 0o644);
      done++;
      setProgress(10 + Math.round((done / files.length) * 50));
    }

    log("Writing custom config.json...");
    const cfgJson = JSON.stringify(config, null, 2) + "\n";
    await pushFile("/var/lib/carthing-hid/config.json", cfgJson, 0o644);
    await runShell("chmod +x /var/lib/carthing-hid/run_hid.py");
    setProgress(70);

    log("Removing stock Spotify across both A/B slots...");
    const rmResp = await fetch("./payload/scripts/remove_spotify.sh", { cache: "no-store" });
    if (rmResp.ok) {
      const rmText = (await rmResp.text()).replace(/\r\n/g, "\n");
      await pushFile("/tmp/remove_spotify.sh", rmText, 0o755);
      const rmOut = await runShell("chmod +x /tmp/remove_spotify.sh && /tmp/remove_spotify.sh");
      if (rmOut.trim()) log(rmOut.trim());
    }
    setProgress(85);

    log("Installing supervisord autostart on both A/B slots...");
    await pushFile("/tmp/carthing-hid.conf", SUPERVISOR_CONF, 0o644);
    await pushFile("/tmp/install_sup.sh", INSTALL_SUP_SCRIPT, 0o755);
    await runShell("chmod +x /tmp/install_sup.sh && /tmp/install_sup.sh");
    setProgress(100);

    log("Installation complete! Syncing and rebooting Car Thing (~15s)...");
    await runShell("sync && reboot");
    await disconnectDevice();
  } catch (err) {
    log(`[!] Install failed: ${err.message || err}`);
  } finally {
    busy = false;
    setProgress(null);
    updateDeviceButtons();
  }
}

async function pushConfigOnly() {
  if (!adb || busy) return;
  busy = true;
  updateDeviceButtons();
  setProgress(30);
  try {
    const cfgJson = JSON.stringify(config, null, 2) + "\n";
    log("Pushing config.json to /var/lib/carthing-hid/config.json...");
    await pushFile("/var/lib/carthing-hid/config.json", cfgJson, 0o644);
    setProgress(75);
    log("Syncing & restarting carthing-hid...");
    const out = await runShell("sync && supervisorctl restart carthing-hid && supervisorctl status carthing-hid");
    log(out.trim() || "Restarted carthing-hid.");
    setProgress(100);
  } catch (err) {
    log(`[!] Push config failed: ${err.message || err}`);
  } finally {
    busy = false;
    setTimeout(() => setProgress(null), 600);
    updateDeviceButtons();
  }
}

async function removeSpotifyOnly() {
  if (!adb || busy) return;
  busy = true;
  updateDeviceButtons();
  setProgress(25);
  try {
    log("Fetching remove_spotify.sh...");
    const resp = await fetch("./payload/scripts/remove_spotify.sh", { cache: "no-store" });
    if (!resp.ok) throw new Error("Could not fetch payload/scripts/remove_spotify.sh");
    const text = (await resp.text()).replace(/\r\n/g, "\n");
    await pushFile("/tmp/remove_spotify.sh", text, 0o755);
    setProgress(65);
    log("Running remove_spotify.sh on both A/B slots...");
    const out = await runShell("chmod +x /tmp/remove_spotify.sh && /tmp/remove_spotify.sh && rm -f /tmp/remove_spotify.sh");
    log(out.trim() || "Spotify removed cleanly.");
    setProgress(100);
  } catch (err) {
    log(`[!] Remove Spotify failed: ${err.message || err}`);
  } finally {
    busy = false;
    setTimeout(() => setProgress(null), 600);
    updateDeviceButtons();
  }
}

async function restoreDeskThing() {
  if (!adb || busy) return;
  busy = true;
  updateDeviceButtons();
  setProgress(25);
  try {
    log("Fetching restore_deskthing.sh...");
    const resp = await fetch("./payload/scripts/restore_deskthing.sh", { cache: "no-store" });
    if (!resp.ok) throw new Error("Could not fetch payload/scripts/restore_deskthing.sh");
    const text = (await resp.text()).replace(/\r\n/g, "\n");
    await pushFile("/tmp/restore_deskthing.sh", text, 0o755);
    setProgress(65);
    log("Disabling Standalone autostart & restoring Chromium on both A/B slots...");
    const out = await runShell(
      "chmod +x /tmp/restore_deskthing.sh && /tmp/restore_deskthing.sh; RC=$?; rm -f /tmp/restore_deskthing.sh; echo EXIT_CODE=$RC"
    );
    log(out.trim());
    setProgress(100);
    if (out.includes("EXIT_CODE=0")) {
      log("DeskThing Chromium mode restored! Click 'Reboot Device', then configure/open DeskThing.");
    } else if (out.includes("EXIT_CODE=2")) {
      log("[!] Chromium binary is missing from flash — re-flash the Thing Labs ADB image via terbium.app (Step 1) once.");
    }
  } catch (err) {
    log(`[!] Restore DeskThing failed: ${err.message || err}`);
  } finally {
    busy = false;
    setTimeout(() => setProgress(null), 600);
    updateDeviceButtons();
  }
}

async function rebootDevice() {
  if (!adb || busy) return;
  try {
    log("Syncing and rebooting Car Thing...");
    await runShell("sync && reboot");
    await disconnectDevice();
  } catch (err) {
    log(`[!] Reboot notice: ${err.message || err}`);
  }
}

/* ---------------- Visual Configurator State ---------------- */

function deepMerge(base, override) {
  const out = structuredClone(base);
  if (!override || typeof override !== "object") return out;
  for (const [k, v] of Object.entries(override)) {
    if (v && typeof v === "object" && !Array.isArray(v) && out[k] && typeof out[k] === "object") {
      out[k] = deepMerge(out[k], v);
    } else {
      out[k] = structuredClone(v);
    }
  }
  return out;
}

function updateJsonPreview() {
  $("jsonPreview").textContent = JSON.stringify(config, null, 2);
}

function renderButtonTable() {
  const container = $("buttonTable");
  container.innerHTML = "";
  const isKbd = activeTab === "keyboard";
  const modeCfg = config.buttons[activeTab];

  for (const slot of BUTTON_SLOTS) {
    const entry = modeCfg[slot.key] || (modeCfg[slot.key] = {});
    const row = document.createElement("div");
    row.className = `btn-row ${isKbd ? "" : "trackpad-row"}`;

    const nameEl = document.createElement("div");
    nameEl.className = "btn-row-name";
    nameEl.textContent = slot.title;
    row.appendChild(nameEl);

    if (slot.hasLabel) {
      const lblInput = document.createElement("input");
      lblInput.type = "text";
      lblInput.maxLength = 6;
      lblInput.placeholder = "Label";
      lblInput.value = entry.label || "";
      lblInput.addEventListener("input", () => {
        entry.label = lblInput.value;
        updateJsonPreview();
      });
      row.appendChild(lblInput);
    } else {
      const spacer = document.createElement("span");
      spacer.className = "muted small";
      spacer.textContent = "(no label)";
      row.appendChild(spacer);
    }

    const actInput = document.createElement("input");
    actInput.type = "text";
    actInput.setAttribute("list", "actionSuggestions");
    actInput.placeholder = "Action (e.g. mouse_left, ctrl+c)";
    actInput.value = entry.action || "";
    actInput.addEventListener("input", () => {
      entry.action = actInput.value.trim();
      updateJsonPreview();
    });
    row.appendChild(actInput);

    if (isKbd) {
      if (slot.hasLabel) {
        const sLbl = document.createElement("input");
        sLbl.type = "text";
        sLbl.maxLength = 6;
        sLbl.placeholder = "Shift Lbl";
        sLbl.value = entry.shift_label || "";
        sLbl.addEventListener("input", () => {
          if (sLbl.value) entry.shift_label = sLbl.value;
          else delete entry.shift_label;
          updateJsonPreview();
        });
        row.appendChild(sLbl);

        const sAct = document.createElement("input");
        sAct.type = "text";
        sAct.setAttribute("list", "actionSuggestions");
        sAct.placeholder = "Shift Action (optional)";
        sAct.value = entry.shift_action || "";
        sAct.addEventListener("input", () => {
          if (sAct.value.trim()) entry.shift_action = sAct.value.trim();
          else delete entry.shift_action;
          updateJsonPreview();
        });
        row.appendChild(sAct);
      } else {
        row.appendChild(document.createElement("span"));
        row.appendChild(document.createElement("span"));
      }
    }

    container.appendChild(row);
  }
}

function syncEditorFromConfig() {
  $("cfgDeviceName").value = config.device_name || "Car Thing HID";
  $("modeVertical").checked = Boolean(config.modes?.vertical_touchpad);
  $("modeHorizontal").checked = Boolean(config.modes?.horizontal_touchpad);
  $("modeKeyboard").checked = Boolean(config.modes?.keyboard);

  $("cfgSensX").value = config.touchpad.sensitivity_x;
  $("valSensX").textContent = Number(config.touchpad.sensitivity_x).toFixed(1);
  $("cfgSensY").value = config.touchpad.sensitivity_y;
  $("valSensY").textContent = Number(config.touchpad.sensitivity_y).toFixed(1);
  $("cfgDeadzone").value = config.touchpad.deadzone_px;
  $("cfgScrollStep").value = config.touchpad.scroll_step_px;
  $("cfgPinchStep").value = config.touchpad.pinch_step_px;
  $("cfgReverseScroll").checked = Boolean(config.touchpad.reverse_dial_scroll);

  renderButtonTable();
  updateJsonPreview();
}

function initUI() {
  if (!("usb" in navigator)) {
    $("webusbWarn").classList.remove("hidden");
    $("btnConnect").disabled = true;
  }

  const dl = $("actionSuggestions");
  for (const act of ACTION_SUGGESTIONS) {
    const opt = document.createElement("option");
    opt.value = act;
    dl.appendChild(opt);
  }

  // Try loading version from payload manifest if hosted
  fetch("./payload/manifest.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((m) => {
      if (m?.version) $("versionBadge").textContent = m.version;
    })
    .catch(() => {});

  $("btnConnect").addEventListener("click", connectDevice);
  $("btnDisconnect").addEventListener("click", disconnectDevice);
  $("btnInstall").addEventListener("click", installStandalone);
  $("btnPushConfig").addEventListener("click", pushConfigOnly);
  $("btnLoadDeviceConfig").addEventListener("click", () => loadConfigFromDevice(false));
  $("btnRemoveSpotify").addEventListener("click", removeSpotifyOnly);
  $("btnRestoreDeskThing").addEventListener("click", restoreDeskThing);
  $("btnReboot").addEventListener("click", rebootDevice);
  $("btnClearLog").addEventListener("click", () => {
    $("logOutput").textContent = "";
  });

  $("cfgDeviceName").addEventListener("input", (e) => {
    config.device_name = e.target.value || "Car Thing HID";
    updateJsonPreview();
  });

  for (const [id, key] of [
    ["modeVertical", "vertical_touchpad"],
    ["modeHorizontal", "horizontal_touchpad"],
    ["modeKeyboard", "keyboard"],
  ]) {
    $(id).addEventListener("change", (e) => {
      config.modes[key] = e.target.checked;
      // Ensure at least one mode remains checked
      if (!config.modes.vertical_touchpad && !config.modes.horizontal_touchpad && !config.modes.keyboard) {
        e.target.checked = true;
        config.modes[key] = true;
      }
      updateJsonPreview();
    });
  }

  $("cfgSensX").addEventListener("input", (e) => {
    config.touchpad.sensitivity_x = parseFloat(e.target.value);
    $("valSensX").textContent = config.touchpad.sensitivity_x.toFixed(1);
    updateJsonPreview();
  });
  $("cfgSensY").addEventListener("input", (e) => {
    config.touchpad.sensitivity_y = parseFloat(e.target.value);
    $("valSensY").textContent = config.touchpad.sensitivity_y.toFixed(1);
    updateJsonPreview();
  });
  $("cfgDeadzone").addEventListener("input", (e) => {
    config.touchpad.deadzone_px = Math.max(0, parseInt(e.target.value || "1", 10));
    updateJsonPreview();
  });
  $("cfgScrollStep").addEventListener("input", (e) => {
    config.touchpad.scroll_step_px = Math.max(6, parseFloat(e.target.value || "20"));
    updateJsonPreview();
  });
  $("cfgPinchStep").addEventListener("input", (e) => {
    config.touchpad.pinch_step_px = Math.max(6, parseFloat(e.target.value || "18"));
    updateJsonPreview();
  });
  $("cfgReverseScroll").addEventListener("change", (e) => {
    config.touchpad.reverse_dial_scroll = e.target.checked;
    updateJsonPreview();
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      activeTab = tab.dataset.tab;
      renderButtonTable();
    });
  });

  $("btnResetDefaults").addEventListener("click", () => {
    config = structuredClone(DEFAULT_CONFIG);
    syncEditorFromConfig();
    log("Reset config.json editor to defaults.");
  });

  $("btnDownloadConfig").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(config, null, 2) + "\n"], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "config.json";
    a.click();
    URL.revokeObjectURL(a.href);
  });

  $("fileImport").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      config = deepMerge(DEFAULT_CONFIG, parsed);
      syncEditorFromConfig();
      log(`Imported ${file.name}.`);
    } catch (err) {
      log(`[!] Invalid JSON file: ${err.message}`);
    }
    e.target.value = "";
  });

  syncEditorFromConfig();
  updateDeviceButtons();

  // Auto-reconnect if the user already authorized this Car Thing in WebUSB
  if ("usb" in navigator) {
    MiniWebAdb.getAuthorizedDevices()
      .then((devs) => {
        if (devs.length === 1 && !adb) {
          log("Found previously authorized Car Thing — auto-connecting...");
          return connectWithUsbDevice(devs[0]);
        }
      })
      .catch((err) => log(`[!] Auto-connect notice: ${err.message || err}`));
  }

  window.addEventListener("beforeunload", () => {
    if (adb) adb.close();
  });
}

initUI();
