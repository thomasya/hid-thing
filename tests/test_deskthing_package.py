import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DT_DIR = REPO_ROOT / "ecosystems" / "deskthing"
for p in (str(REPO_ROOT / "src"), str(DT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_zip  # noqa: E402

from carthing_hid.keyboard import build_keyboard_layout  # noqa: E402
from carthing_hid.ui.ipc_bridge import IPCBridge  # noqa: E402


class TestDeskThingPackage(unittest.TestCase):
    def test_manifest_and_icon_valid(self):
        manifest = json.loads((DT_DIR / "manifest.json").read_text(encoding="utf-8"))
        for key in (
            "id",
            "name",
            "label",
            "version",
            "main",
            "client",
            "icon",
            "isWebApp",
            "isLocalApp",
            "platforms",
            "requiredVersions",
        ):
            self.assertIn(key, manifest)
        self.assertEqual(manifest["id"], "carthing-hid")
        self.assertEqual(manifest["main"], "server/index.js")
        self.assertEqual(manifest["client"], "client/index.html")
        self.assertEqual(manifest["icon"], "carthing-hid")
        self.assertTrue(manifest["isWebApp"])
        self.assertFalse(manifest["isLocalApp"])
        self.assertNotIn("utilityOnly", manifest.get("tags", []))
        for plat in ("windows", "linux", "macos"):
            self.assertIn(plat, manifest["platforms"])
        self.assertIn("server", manifest["requiredVersions"])
        self.assertIn("client", manifest["requiredVersions"])
        ET.parse(DT_DIR / "icon.svg")

        srv_pkg = json.loads((DT_DIR / "server" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(srv_pkg.get("type"), "module")

    def test_build_deskthing_zip_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = build_zip.build_deskthing_zip(repo_root=REPO_ROOT, out_dir=tmp, version="v9.8.7")
            self.assertTrue(os.path.exists(zp))
            with zipfile.ZipFile(zp, "r") as zf:
                names = set(zf.namelist())
                for req in (
                    "manifest.json",
                    "icon.svg",
                    "icons/carthing-hid.svg",
                    "server/index.js",
                    "server/package.json",
                    "client/index.html",
                    "client/style.css",
                    "client/app.js",
                    "payload/run_hid.py",
                    "payload/config.json",
                    "payload/carthing_hid/__init__.py",
                    "payload/carthing_hid/bluetooth.py",
                    "payload/carthing_hid/controller.py",
                    "payload/carthing_hid/ui/ipc_bridge.py",
                ):
                    self.assertIn(req, names, f"Missing {req} in DeskThing zip")
                # Ensure no __pycache__ or .pyc leaked into archive
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))
                bundled_manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                self.assertEqual(bundled_manifest["version"], "9.8.7")
                self.assertIn(bundled_manifest["id"], pathlib.Path(zp).name)

            # Verify DeskThing v0.11 repository metadata (latest.json)
            import hashlib

            latest_path = pathlib.Path(tmp) / "latest.json"
            self.assertTrue(latest_path.is_file(), "Missing latest.json next to DeskThing zip")
            latest = json.loads(latest_path.read_text(encoding="utf-8"))
            self.assertEqual(latest["meta_type"], "app")
            self.assertEqual(latest["appManifest"]["id"], "carthing-hid")
            self.assertEqual(latest["appManifest"]["version"], "9.8.7")
            self.assertEqual(latest["hashAlgorithm"], "sha512")
            self.assertEqual(latest["hash"], hashlib.sha512(pathlib.Path(zp).read_bytes()).hexdigest())
            self.assertEqual(latest["size"], pathlib.Path(zp).stat().st_size)
            self.assertTrue(latest["icon"].startswith("data:image/svg+xml;base64,"))
            self.assertTrue(latest["updateUrl"].endswith("/releases/download/v9.8.7/carthing-hid-deskthing-v9.8.7.zip"))

    def test_ipc_initial_snapshot_includes_kbd_layout(self):
        bridge = IPCBridge(transport="ws-ipc", port=0)
        bridge.update_state(kbd_keys=build_keyboard_layout())
        snap_initial = bridge.snapshot_state(include_layout=True)
        snap_regular = bridge.snapshot_state(include_layout=False)
        self.assertIn("kbd_keys", snap_initial)
        self.assertGreaterEqual(len(snap_initial["kbd_keys"]), 40)
        self.assertNotIn("kbd_keys", snap_regular)

    def test_client_chrome69_compatibility(self):
        """Car Thing's on-device Chromium is Chrome 69 (V8 6.9): forbid ES2020+/Flexbox-gap syntax."""
        js = (DT_DIR / "client" / "app.js").read_text(encoding="utf-8")
        css = (DT_DIR / "client" / "style.css").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\?\.", js), "Optional chaining (?.) breaks Chrome 69")
        self.assertIsNone(re.search(r"\?\?", js), "Nullish coalescing (??) breaks Chrome 69")
        self.assertIsNone(re.search(r"catch\s*\{", js), "Bare catch {} avoided for Chrome 69 compatibility")
        self.assertIsNone(re.search(r"\bgap\s*:", css), "Flexbox gap is unsupported in Chrome 69")
        self.assertIsNone(re.search(r"\binset\s*:", css), "CSS inset is unsupported in Chrome 69")

    def test_client_dom_ids_match_html(self):
        """Every static $('...') lookup in client/app.js must exist as an id in client/index.html."""
        html = (DT_DIR / "client" / "index.html").read_text(encoding="utf-8")
        js = (DT_DIR / "client" / "app.js").read_text(encoding="utf-8")
        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set(re.findall(r'\$\("([^"]+)"\)', js))
        self.assertTrue(len(js_ids) > 0)
        missing = sorted(js_ids - html_ids)
        self.assertEqual(missing, [], f"client/app.js references missing HTML IDs: {missing}")

    def test_switch_scripts_preserve_chromium_and_restore_cleanly(self):
        rm_sh = (REPO_ROOT / "scripts" / "remove_spotify.sh").read_text(encoding="utf-8")
        res_sh = (REPO_ROOT / "scripts" / "restore_deskthing.sh").read_text(encoding="utf-8")
        self.assertNotIn("rm -rf", rm_sh, "remove_spotify.sh must keep Chromium on disk for DeskThing switching")
        self.assertIn("/dev/system_a", rm_sh)
        self.assertIn("/dev/system_b", rm_sh)
        self.assertIn("supervisord.conf.orig", res_sh)
        self.assertIn("carthing-hid.conf", res_sh)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_js_syntax_and_deskthing_worker_lifecycle(self):
        for js_file in (
            DT_DIR / "server" / "index.js",
            DT_DIR / "client" / "app.js",
            REPO_ROOT / "web" / "app.js",
        ):
            res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Syntax error in {js_file}: {res.stderr}")

        # Verify DeskThing v0.11 direct Worker lifecycle (start -> settings + started -> stop -> stopped)
        # using a dummy ADB_PATH script that exits non-zero so no real ADB device is touched.
        server_js = (DT_DIR / "server" / "index.js").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            fake_adb = pathlib.Path(tmp) / ("fake-adb.cmd" if os.name == "nt" else "fake-adb.sh")
            fake_adb.write_text("@exit /b 1\r\n" if os.name == "nt" else "#!/bin/sh\nexit 1\n", encoding="utf-8")
            if os.name != "nt":
                os.chmod(fake_adb, 0o755)

            worker_probe = (
                "const { Worker } = require('node:worker_threads');\n"
                f"const w = new Worker({json.dumps(str(server_js))}, {{\n"
                f"  env: {{ ...process.env, ADB_PATH: {json.dumps(str(fake_adb))} }}\n"
                "});\n"
                "const seen = [];\n"
                "w.on('message', (m) => {\n"
                "  seen.push(m.type);\n"
                "  if (m.type === 'started') w.postMessage({ type: 'stop' });\n"
                "  if (m.type === 'stopped') {\n"
                "    console.log(JSON.stringify(seen));\n"
                "    w.terminate().then(() => process.exit(0));\n"
                "  }\n"
                "});\n"
                "w.on('error', (e) => { console.error(e); process.exit(1); });\n"
                "w.postMessage({ type: 'start' });\n"
                "setTimeout(() => { console.error('TIMEOUT', seen); process.exit(2); }, 5000);\n"
            )
            res = subprocess.run(
                ["node", "-e", worker_probe],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(res.returncode, 0, f"Worker lifecycle failed: stdout={res.stdout} stderr={res.stderr}")
            last_line = [ln for ln in res.stdout.splitlines() if ln.strip().startswith("[")][-1]
            seen = json.loads(last_line)
            self.assertIn("data", seen)
            self.assertIn("started", seen)
            self.assertIn("stopped", seen)

    def test_ignore_back_btn_prevents_deskthing_conflict(self):
        from carthing_hid.constants import EV_KEY, KEY_ESC_BTN, MODE_VERTICAL_PAD
        from carthing_hid.controller import CarThingHID

        app = CarThingHID(base_dir=str(REPO_ROOT), ui_mode="headless", enable_evdev=False, ignore_back_btn=True)
        self.assertEqual(app.mode, MODE_VERTICAL_PAD)
        # Physical Back press must be ignored when --ignore-back-btn is active (owned by DeskThing)
        app._handle_button_event(EV_KEY, KEY_ESC_BTN, 1)
        self.assertEqual(app.mode, MODE_VERTICAL_PAD)
        # On-screen MODE pill (toggle_mode IPC command) still cycles modes cleanly
        app.handle_ipc_command({"cmd": "toggle_mode"})
        self.assertNotEqual(app.mode, MODE_VERTICAL_PAD)

        srv_js = (DT_DIR / "server" / "index.js").read_text(encoding="utf-8")
        self.assertIn("--ignore-back-btn", srv_js)


if __name__ == "__main__":
    unittest.main()
