"use strict";
/**
 * Minimal DeskThing Server ADB Bootstrapper for Car Thing HID.
 *
 * Zero PC-side HID logic: all Bluetooth Classic HID (L2CAP PSM 17 & 19),
 * 2-finger gestures, and keyboard handling run natively on the Car Thing
 * via Python (`run_hid.py --ui ws-ipc --port 8766`).
 *
 * This script only:
 *   1. Deploys bundled payload/ to /var/lib/carthing-hid/ over ADB.
 *   2. Starts `run_hid.py --standalone --ui ws-ipc --port 8766` on the Car Thing.
 *   3. Sets up `adb forward tcp:8766 tcp:8766` for DeskThing Web Client preview.
 *   4. Optionally syncs DeskThing app settings to /var/lib/carthing-hid/config.json.
 */

const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const WS_PORT = 8766;
const REMOTE_DIR = "/var/lib/carthing-hid";
const PAYLOAD_DIR = path.join(__dirname, "..", "payload");

function runAdb(args, timeoutMs = 15000) {
  const adbBin = process.env.ADB_PATH || "adb";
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

function deployAndStartDaemon(log = console.log) {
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
  const running = runAdb(["shell", `ps | grep '[r]un_hid.py.*ws-ipc' || true`]);
  if (!running) {
    log(`[carthing-hid] Starting on-device Bluetooth HID daemon (--ui ws-ipc --port ${WS_PORT})...`);
    runAdb([
      "shell",
      `nohup /usr/bin/python3 ${REMOTE_DIR}/run_hid.py --standalone --keep-bluez --ui ws-ipc --port ${WS_PORT} >/var/log/carthing-hid-ws.log 2>&1 </dev/null &`,
    ]);
  } else {
    log("[carthing-hid] On-device Bluetooth HID daemon already running.");
  }
  return true;
}

function stopDaemon(log = console.log) {
  if (!hasConnectedDevice()) return;
  try {
    runAdb(["shell", "pkill -f '[r]un_hid.py.*ws-ipc' || true"], 5000);
    log("[carthing-hid] Stopped on-device ws-ipc HID daemon.");
  } catch {
    // ignore
  }
}

function applyDeskThingSettings(settings, log = console.log) {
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
    const tmp = path.join(require("os").tmpdir(), "carthing-hid-dt-cfg.json");
    fs.writeFileSync(tmp, JSON.stringify(cfg, null, 2) + "\n", "utf8");
    runAdb(["push", tmp, `${REMOTE_DIR}/config.json`]);
    fs.unlinkSync(tmp);
    stopDaemon(log);
    deployAndStartDaemon(log);
  } catch (err) {
    log(`[carthing-hid] Settings sync notice: ${err.message || err}`);
  }
}

function initDeskThing() {
  let DeskThing = null;
  for (const modName of ["@deskthing/server", "deskthing-server"]) {
    try {
      const mod = require(modName);
      DeskThing = mod.DeskThing || mod.default || mod;
      if (DeskThing && typeof DeskThing.getInstance === "function") {
        DeskThing = DeskThing.getInstance();
      }
      break;
    } catch {
      // module not present in standalone node invocation
    }
  }

  if (!DeskThing || typeof DeskThing.on !== "function") {
    return;
  }

  DeskThing.on("start", () => {
    try {
      if (typeof DeskThing.initSettings === "function") {
        DeskThing.initSettings({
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
        });
      }
    } catch {
      // optional settings API varies across DeskThing versions
    }
    deployAndStartDaemon();
  });

  DeskThing.on("settings", (data) => applyDeskThingSettings(data?.payload || data));
  DeskThing.on("stop", () => stopDaemon());
  DeskThing.on("purge", () => stopDaemon());
}

initDeskThing();

if (require.main === module) {
  if (process.argv.includes("--stop")) {
    stopDaemon();
  } else {
    deployAndStartDaemon();
  }
}

module.exports = { deployAndStartDaemon, stopDaemon, applyDeskThingSettings };
