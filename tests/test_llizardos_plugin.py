import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
LLZ_DIR = REPO_ROOT / "ecosystems" / "llizardos"
for p in (str(REPO_ROOT / "src"), str(LLZ_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_bundle  # noqa: E402


class TestLlizardOSPlugin(unittest.TestCase):
    def test_abi_headers_and_plugin_entrypoint(self):
        plugin_h = (LLZ_DIR / "include" / "llizard_plugin.h").read_text(encoding="utf-8")
        input_h = (LLZ_DIR / "include" / "llz_sdk_input.h").read_text(encoding="utf-8")
        plugin_c = (LLZ_DIR / "salamander_hid.c").read_text(encoding="utf-8")

        self.assertIn("typedef struct LlzPluginAPI", plugin_h)
        self.assertIn("handles_back_button", plugin_h)
        self.assertIn("LLZ_CATEGORY_UTILITIES", plugin_h)
        self.assertIn("LlzInputState", input_h)
        self.assertIn("backClick", input_h)
        self.assertIn("backHold", input_h)

        # Must export LlzGetPlugin symbol expected by pautown/llizard plugin_loader.c
        self.assertRegex(plugin_c, r"const\s+LlzPluginAPI\s*\*\s*LlzGetPlugin\s*\(\s*void\s*\)")
        self.assertIn(".handles_back_button = true", plugin_c)
        self.assertIn(".category = LLZ_CATEGORY_UTILITIES", plugin_c)

    def test_installer_uses_keep_bluez_and_unix_socket(self):
        sh = (LLZ_DIR / "install_llizardos.sh").read_text(encoding="utf-8")
        self.assertIn("--keep-bluez", sh)
        self.assertIn("--start-paused", sh)
        self.assertIn("--ui sock", sh)
        self.assertIn("mount -o remount,rw /", sh)
        self.assertIn("/run/runit/supervise.carthing-hid", sh)
        self.assertIn("/usr/lib/llizard/plugins", sh)

    def test_build_llizardos_bundle_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = build_bundle.build_llizardos_bundle(repo_root=REPO_ROOT, out_dir=tmp, version="v9.8.7")
            self.assertTrue(os.path.exists(zp))
            with zipfile.ZipFile(zp, "r") as zf:
                names = set(zf.namelist())
                for req in (
                    "Makefile",
                    "README.md",
                    "install_llizardos.sh",
                    "salamander_hid.c",
                    "ipc_client.h",
                    "ipc_client.c",
                    "include/llizard_plugin.h",
                    "include/llz_sdk_input.h",
                    "include/raylib_abi.h",
                    "payload/run_hid.py",
                    "payload/config.json",
                    "payload/carthing_hid/__init__.py",
                    "payload/carthing_hid/ui/ipc_bridge.py",
                ):
                    self.assertIn(req, names, f"Missing {req} in llizardOS bundle")
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))

    @unittest.skipUnless(os.name == "posix" and shutil.which("gcc"), "POSIX + gcc required for native C build test")
    def test_native_c_compile_and_ipc_parser(self):
        res_test = subprocess.run(["make", "test"], cwd=str(LLZ_DIR), capture_output=True, text=True)
        self.assertEqual(res_test.returncode, 0, f"make test failed: {res_test.stdout}\n{res_test.stderr}")

        res_so = subprocess.run(["make", "all"], cwd=str(LLZ_DIR), capture_output=True, text=True)
        self.assertEqual(res_so.returncode, 0, f"make all failed: {res_so.stdout}\n{res_so.stderr}")
        self.assertTrue((LLZ_DIR / "hid_thing.so").is_file())
        subprocess.run(["make", "clean"], cwd=str(LLZ_DIR), check=True)

    def test_ipc_client_commands_match_controller_handlers(self):
        ipc_c = (LLZ_DIR / "ipc_client.c").read_text(encoding="utf-8")
        ctrl_py = (REPO_ROOT / "src" / "carthing_hid" / "controller.py").read_text(encoding="utf-8")
        cmds = set(re.findall(r'\\"cmd\\":\\"([a-z_]+)\\"', ipc_c))
        self.assertTrue(len(cmds) >= 8)
        for cmd in cmds:
            self.assertIn(f'"{cmd}"', ctrl_py, f"C IPC client command {cmd!r} not handled in controller.py")

    def test_start_paused_cli_flag(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("run_hid_mod", str(REPO_ROOT / "scripts" / "run_hid.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        args = mod.build_arg_parser().parse_args(["--standalone", "--keep-bluez", "--start-paused", "--ui", "sock"])
        self.assertTrue(args.start_paused)
        self.assertTrue(args.keep_bluez)
        self.assertEqual(args.ui, "sock")


if __name__ == "__main__":
    unittest.main()
