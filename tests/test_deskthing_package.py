import json
import os
import pathlib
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
        for key in ("id", "name", "label", "version", "main", "client", "icon", "isWebApp", "isLocalApp", "platforms"):
            self.assertIn(key, manifest)
        self.assertEqual(manifest["main"], "server/index.js")
        self.assertEqual(manifest["client"], "client/index.html")
        self.assertTrue(manifest["isWebApp"])
        self.assertFalse(manifest["isLocalApp"])
        self.assertNotIn("utilityOnly", manifest.get("tags", []))
        ET.parse(DT_DIR / "icon.svg")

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
        import re

        js = (DT_DIR / "client" / "app.js").read_text(encoding="utf-8")
        css = (DT_DIR / "client" / "style.css").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\?\.", js), "Optional chaining (?.) breaks Chrome 69")
        self.assertIsNone(re.search(r"\?\?", js), "Nullish coalescing (??) breaks Chrome 69")
        self.assertIsNone(re.search(r"catch\s*\{", js), "Bare catch {} avoided for Chrome 69 compatibility")
        self.assertIsNone(re.search(r"\bgap\s*:", css), "Flexbox gap is unsupported in Chrome 69")
        self.assertIsNone(re.search(r"\binset\s*:", css), "CSS inset is unsupported in Chrome 69")


if __name__ == "__main__":
    unittest.main()
