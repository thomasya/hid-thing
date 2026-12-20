#!/usr/bin/env python3
"""Packages the llizardOS Salamander plugin bundle (.zip) with optional prebuilt aarch64 hid_thing.so."""

import pathlib
import re
import sys
import zipfile


def read_app_version(repo_root):
    init_text = (repo_root / "src" / "carthing_hid" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', init_text)
    return m.group(1) if m else "v0.0.0"


def build_llizardos_bundle(repo_root=None, out_dir=None, version=None):
    repo_root = pathlib.Path(repo_root) if repo_root else pathlib.Path(__file__).resolve().parents[2]
    llz_dir = repo_root / "ecosystems" / "llizardos"
    out_dir = pathlib.Path(out_dir) if out_dir else (repo_root / "dist")
    out_dir.mkdir(parents=True, exist_ok=True)

    ver_tag = version or read_app_version(repo_root)
    zip_path = out_dir / f"hid-thing-llizardos-{ver_tag}.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_name in (
            "Makefile",
            "README.md",
            "install_llizardos.sh",
            "salamander_hid.c",
            "ipc_client.h",
            "ipc_client.c",
            "include/llizard_plugin.h",
            "include/llz_sdk_input.h",
            "include/raylib_abi.h",
        ):
            src = llz_dir / rel_name
            if src.is_file():
                zf.write(src, rel_name)

        so_file = llz_dir / "hid_thing.so"
        if so_file.is_file():
            zf.write(so_file, "hid_thing.so")

        # Bundle shared on-device Python Bluetooth HID core
        zf.write(repo_root / "scripts" / "run_hid.py", "payload/run_hid.py")
        zf.write(repo_root / "config.json", "payload/config.json")
        for py_file in sorted((repo_root / "src" / "carthing_hid").rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(repo_root / "src").as_posix()
            zf.write(py_file, f"payload/{rel}")

    print(f"Built llizardOS bundle -> {zip_path}")
    return zip_path


if __name__ == "__main__":
    ver = sys.argv[1] if len(sys.argv) > 1 else None
    build_llizardos_bundle(version=ver)
