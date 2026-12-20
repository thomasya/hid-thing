/**
 * Minimal DeskThing Server ADB Bootstrapper for Car Thing HID (ES Module).
 *
 * Zero PC-side HID logic: all Bluetooth Classic HID (L2CAP PSM 17 & 19),
 * 2-finger gestures, and keyboard handling run natively on the Car Thing
 * via Python (`run_hid.py --standalone --ui ws-ipc --port 8766`).
 *
 * Implements the DeskThing v0.11 AppProcess host contract (`export { DeskThing }`)
 * with zero npm dependencies:
 *   1. Deploys bundled payload/ to /var/lib/carthing-hid/ over ADB.
 *   2. Starts `run_hid.py --standalone --ui ws-ipc --port 8766` on the Car Thing.
 *   3. Sets up `adb forward tcp:8766 tcp:8766` for DeskThing PC web preview.
 *   4. Optionally syncs DeskThing app settings to /var/lib/carthing-hid/config.json.
 */

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { isMainThread, parentPort } from "node:worker_threads";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const WS_PORT = 8766;
const REMOTE_DIR = "/var/lib/carthing-hid";
const PAYLOAD_DIR = path.join(__dirname, "..", "payload");

function resolveAdbBinary() {
  if (process.env.ADB_PATH && fs.existsSync(process.env.ADB_PATH)) {
    return process.env.ADB_PATH;
  }
  const candidates = [];
  if (process.platform === "win32") {
    const localApp = process.env.LOCALAPPDATA || "";
    const appData = process.env.APPDATA || "";
    candidates.push(
      path.join(localApp, "Programs", "deskthing", "resources", "win", "adb.exe"),
      path.join(localApp, "Programs", "deskthing", "resources", "adb", "adb.exe"),
      path.join(appData, "deskthing", "adb", "adb.exe"),
      path.join(localApp, "Android", "Sdk", "platform-tools", "adb.exe")
    );
  }
  for (const c of candidates) {
    if (c && fs.existsSync(c)) return c;
  }
  return "adb";
}

function runAdb(args, timeoutMs = 20000) {
  const adbBin = resolveAdbBinary();
  return execFileSync(adbBin, args, {
    encoding: "utf8",
    timeout: timeoutMs,
    stdio: ["ignore", "pipe", "pipe"],
  }).trim();
}

function hasConnectedDevice() {
  try {
    const out = runAdb(["devices"], 5000);
    return /\tdevice\b/.test(out);
  } catch {
    return false;
  }
}

export function deployAndStartDaemon(log = console.log) {
  if (!hasConnectedDevice()) {
    log("[carthing-hid] No Car Thing detected via ADB yet; skipping bootstrap.");
    return false;
  }

  const runHidSrc = path.join(PAYLOAD_DIR, "run_hid.py");
  const pkgSrc = path.join(PAYLOAD_DIR, "carthing_hid");
  const cfgSrc = path.join(PAYLOAD_DIR, "config.json");

  if (fs.existsSync(runHidSrc) && fs.existsSync(pkgSrc)) {
    log("[carthing-hid] Deploying on-device Bluetooth HID core to /var/lib/carthing-hid/...");
    runAdb(["shell", `rm -rf ${REMOTE_DIR}/carthing_hid && mkdir -p ${REMOTE_DIR}`]);
    runAdb(["push", runHidSrc, `${REMOTE_DIR}/run_hid.py`]);
    runAdb(["push", pkgSrc, `${REMOTE_DIR}/carthing_hid`]);
    if (fs.existsSync(cfgSrc)) {
      const hasCfg = runAdb(["shell", `[ -f ${REMOTE_DIR}/config.json ] && echo YES || echo NO`]);
      if (hasCfg !== "YES") {
        runAdb(["push", cfgSrc, `${REMOTE_DIR}/config.json`]);
      }
    }
    runAdb(["shell", `chmod +x ${REMOTE_DIR}/run_hid.py && sync`]);
  }

  // Forward port so DeskThing's PC web preview can also connect to ws://127.0.0.1:8766
  try {
    runAdb(["forward", `tcp:${WS_PORT}`, `tcp:${WS_PORT}`], 5000);
  } catch {
    // Non-fatal; on-device Chromium connects directly to 127.0.0.1:8766
  }

  // Start on-device ws-ipc HID daemon if not already running
  // Note: /var/log is on the read-only rootfs, so log to writable /tmp/ and sleep 1s so adbd lets nohup detach cleanly.
  // --ignore-back-btn lets DeskThing own the physical Back button (apps list) while the on-screen MODE pill switches HID modes.
  const running = runAdb(["shell", `ps | grep '[r]un_hid.py.*ws-ipc' || true`]);
  if (!running) {
    log(`[carthing-hid] Starting on-device Bluetooth HID daemon (--ui ws-ipc --ignore-back-btn --port ${WS_PORT})...`);
    runAdb([
      "shell",
      `sh -c 'nohup /usr/bin/python3 -u ${REMOTE_DIR}/run_hid.py --standalone --ui ws-ipc --ignore-back-btn --port ${WS_PORT} >/tmp/carthing-hid-ws.log 2>&1 </dev/null & sleep 1'`,
    ]);
  } else {
    log("[carthing-hid] On-device Bluetooth HID daemon already running.");
  }
  return true;
}

export function stopDaemon(log = console.log) {
  if (!hasConnectedDevice()) return;
  try {
    runAdb(["shell", "pkill -f '[r]un_hid.py.*ws-ipc' || true"], 5000);
    log("[carthing-hid] Stopped on-device ws-ipc HID daemon.");
  } catch {
    // ignore
  }
}

export function applyDeskThingSettings(settings, log = console.log) {
  if (!settings || !hasConnectedDevice()) return;
  try {
    const raw = runAdb(["shell", `cat ${REMOTE_DIR}/config.json 2>/dev/null || echo '{}'`]);
    const cfg = JSON.parse(raw || "{}");
    if (settings.device_name?.value) cfg.device_name = String(settings.device_name.value);
    if (settings.sensitivity?.value != null) {
      const s = parseFloat(settings.sensitivity.value);
      if (!Number.isNaN(s) && s >= 0.4 && s <= 3.0) {
        cfg.touchpad = Object.assign({}, cfg.touchpad, { sensitivity_x: s, sensitivity_y: s });
      }
    }
    const tmp = path.join(os.tmpdir(), "carthing-hid-dt-cfg.json");
    fs.writeFileSync(tmp, JSON.stringify(cfg, null, 2) + "\n", "utf8");
    runAdb(["push", tmp, `${REMOTE_DIR}/config.json`]);
    fs.unlinkSync(tmp);
    stopDaemon(log);
    deployAndStartDaemon(log);
  } catch (err) {
    log(`[carthing-hid] Settings sync notice: ${err.message || err}`);
  }
}

/**
 * Zero-dependency DeskThing v0.11 AppProcess host adapter.
 * DeskThing imports `{ DeskThing }` from `server/index.js` and invokes:
 *   DeskThing.start({ toServer, SysEvents })
 *   DeskThing.stop()
 *   DeskThing.purge()
 *   DeskThing.toClient(data)
 */
export const DeskThing = {
  _toServer: null,
  _keepAlive: null,
  _checking: false,

  _ensureRunning() {
    if (this._checking) return;
    this._checking = true;
    try {
      if (!hasConnectedDevice()) return;
      const running = runAdb(["shell", `ps | grep '[r]un_hid.py.*ws-ipc' || true`], 5000);
      if (!running) {
        deployAndStartDaemon();
      }
    } catch (err) {
      console.error("[carthing-hid] Watchdog notice:", err && err.message ? err.message : err);
    } finally {
      this._checking = false;
    }
  },

  start(context = {}) {
    this._toServer = typeof context.toServer === "function" ? context.toServer : null;
    if (!this._keepAlive) {
      // Keep the Node worker alive and auto-restart the on-device daemon if the Car Thing reboots/replugs
      this._keepAlive = setInterval(() => this._ensureRunning(), 10000);
    }
    try {
      if (this._toServer) {
        this._toServer({
          type: "set",
          request: "settings",
          payload: {
            device_name: {
              label: "Bluetooth Device Name",
              type: "string",
              value: "Car Thing HID",
            },
            sensitivity: {
              label: "Trackpad Sensitivity (0.4 - 3.0)",
              type: "number",
              value: 1.3,
              min: 0.4,
              max: 3.0,
            },
          },
        });
      }
    } catch {
      // Optional settings registration; never block daemon startup
    }

    // Defer ADB deploy/start slightly so DeskThing immediately receives the 'started' ack
    setImmediate(() => {
      try {
        deployAndStartDaemon();
      } catch (err) {
        console.error("[carthing-hid] Bootstrap error:", err && err.message ? err.message : err);
      }
    });
  },

  async stop() {
    if (this._keepAlive) {
      clearInterval(this._keepAlive);
      this._keepAlive = null;
    }
    try {
      stopDaemon();
    } catch (err) {
      console.error("[carthing-hid] Stop notice:", err && err.message ? err.message : err);
    }
  },

  purge() {
    if (this._keepAlive) {
      clearInterval(this._keepAlive);
      this._keepAlive = null;
    }
    try {
      stopDaemon();
    } catch {
      // ignore
    }
  },

  async toClient(data) {
    if (!data || typeof data !== "object") return;
    if (data.type === "settings" || (data.type === "set" && data.request === "settings")) {
      applyDeskThingSettings(data.payload || data);
    }
  },
};

export default DeskThing;

// DeskThing v0.11+ spawns `new Worker("server/index.js")` directly via worker_threads
if (!isMainThread && parentPort) {
  parentPort.on("message", async (msg) => {
    if (!msg || typeof msg !== "object") return;
    switch (msg.type) {
      case "start":
        DeskThing.start({
          toServer: (payload) =>
            parentPort.postMessage({
              version: "0.11.0",
              type: "data",
              payload,
            }),
        });
        parentPort.postMessage({ version: "0.11.0", type: "started" });
        break;
      case "stop":
        await DeskThing.stop();
        parentPort.postMessage({ version: "0.11.0", type: "stopped" });
        break;
      case "purge":
        DeskThing.purge();
        break;
      case "data":
        await DeskThing.toClient(msg.payload);
        break;
    }
  });
} else if (isMainThread && process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename)) {
  // Direct CLI execution (`node server/index.js` or `node server/index.js --stop`)
  if (process.argv.includes("--stop")) {
    stopDaemon();
  } else {
    deployAndStartDaemon();
  }
}
