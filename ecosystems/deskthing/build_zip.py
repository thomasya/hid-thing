#!/usr/bin/env python3
"""Packages the DeskThing app (.zip) and DeskThing v0.11 repository metadata (latest.json)."""

import base64
import hashlib
import json
import pathlib
import re
import sys
import time
import zipfile

REPO_URL = "https://github.com/thomasya/hid-thing"


def read_app_version(repo_root):
    init_text = (repo_root / "src" / "carthing_hid" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', init_text)
    return m.group(1) if m else "v0.0.0"


def build_deskthing_zip(repo_root=None, out_dir=None, version=None):
    repo_root = pathlib.Path(repo_root) if repo_root else pathlib.Path(__file__).resolve().parents[2]
    dt_dir = repo_root / "ecosystems" / "deskthing"
    out_dir = pathlib.Path(out_dir) if out_dir else (repo_root / "dist")
    out_dir.mkdir(parents=True, exist_ok=True)

    ver_tag = version or read_app_version(repo_root)
    semver = ver_tag.lstrip("v")

    manifest = json.loads((dt_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = semver
    app_id = manifest["id"]

    # Filename includes manifest["id"] ("carthing-hid") so DeskThing's release matcher always finds it.
    zip_name = f"{app_id}-deskthing-{ver_tag}.zip"
    zip_path = out_dir / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        zf.write(dt_dir / "icon.svg", "icon.svg")
        zf.write(dt_dir / "icon.svg", f"icons/{app_id}.svg")
        zf.write(dt_dir / "server" / "index.js", "server/index.js")
        zf.write(dt_dir / "server" / "package.json", "server/package.json")

        for client_file in sorted((dt_dir / "client").rglob("*")):
            if client_file.is_file():
                rel = client_file.relative_to(dt_dir).as_posix()
                zf.write(client_file, rel)

        # Bundle on-device Python HID core so DeskThing deploys everything self-contained
        zf.write(repo_root / "scripts" / "run_hid.py", "payload/run_hid.py")
        zf.write(repo_root / "config.json", "payload/config.json")
        for py_file in sorted((repo_root / "src" / "carthing_hid").rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(repo_root / "src").as_posix()
            zf.write(py_file, f"payload/{rel}")

    # Generate DeskThing v0.11 repository metadata (latest.json) for direct Add Repository / Auto-Update
    zip_bytes = zip_path.read_bytes()
    icon_b64 = base64.b64encode((dt_dir / "icon.svg").read_bytes()).decode("ascii")
    now_ms = int(time.time() * 1000)
    repo_url = manifest.get("repository") or REPO_URL
    latest_meta = {
        "meta_version": "0.11.8",
        "meta_type": "app",
        "repository": repo_url,
        "icon": f"data:image/svg+xml;base64,{icon_b64}",
        "size": len(zip_bytes),
        "appManifest": manifest,
        "updateUrl": f"{repo_url}/releases/download/{ver_tag}/{zip_name}",
        "hash": hashlib.sha512(zip_bytes).hexdigest(),
        "hashAlgorithm": "sha512",
        "updatedAt": now_ms,
        "createdAt": now_ms,
    }
    latest_path = out_dir / "latest.json"
    latest_path.write_text(json.dumps(latest_meta, indent=2) + "\n", encoding="utf-8")

    print(f"Built DeskThing package -> {zip_path}")
    print(f"Built DeskThing metadata -> {latest_path}")
    return zip_path


if __name__ == "__main__":
    ver = sys.argv[1] if len(sys.argv) > 1 else None
    build_deskthing_zip(version=ver)
