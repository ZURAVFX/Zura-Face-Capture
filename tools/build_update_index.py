# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a Blender extension index from an already-built release ZIP. Never publish."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
ASSET = "Zura-Face-Capture.zip"
RELEASES = "https://github.com/ZURAVFX/Zura-Face-Capture/releases"


def stage(blender, archive, destination, local=False):
    # Only scan this ZIP, even if a parent directory contains other packages.
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        work = Path(temp)
        copy = work / ASSET
        shutil.copyfile(archive, copy)
        with ZipFile(copy) as package:
            if package.namelist().count("blender_manifest.toml") != 1:
                raise ValueError("Expected one blender_manifest.toml at the root of the ZIP")
            manifest = tomllib.loads(package.read("blender_manifest.toml").decode())
            if manifest["id"] != "zura_face_capture" or "__init__.py" not in package.namelist():
                raise ValueError("Expected the installable Zura Face Capture ZIP")
        command = [str(blender), "--background", "--factory-startup", "--command", "extension"]
        subprocess.run([*command, "validate", str(copy)], check=True)
        subprocess.run([*command, "server-generate", "--repo-dir", str(work)], check=True)
        index = work / "index.json"
        data = json.loads(index.read_text(encoding="utf-8"))
        entry, = data["data"]
        with copy.open("rb") as handle:
            digest = "sha256:" + hashlib.file_digest(handle, "sha256").hexdigest()
        if (entry["id"] != manifest["id"] or entry["version"] != manifest["version"]
                or entry["archive_hash"] != digest or entry["archive_size"] != copy.stat().st_size):
            raise ValueError("Generated repository metadata does not match the release ZIP")
        if not local:
            # A cached index must continue to fetch precisely the ZIP it hashed.
            entry["archive_url"] = f"{RELEASES}/download/v{entry['version']}/{ASSET}"
            index.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        if archive.resolve() != (destination / ASSET).resolve():
            copy.replace(destination / ASSET)
        index.replace(destination / "index.json")
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="blender", help="Blender 4.5+ executable")
    parser.add_argument("--archive", type=Path, default=ROOT / ASSET, help="ZIP built by build.py")
    parser.add_argument("--output-dir", type=Path, required=True, help="Staging directory for ZIP and index.json")
    parser.add_argument("--local", action="store_true", help="Keep relative paths for offline testing")
    args = parser.parse_args()
    target = args.output_dir.resolve()
    entry = stage(args.blender, args.archive, target, args.local)
    print(f"Staged {entry['id']} {entry['version']} in {target}")
    print(entry["archive_url"], entry["archive_hash"])
    print("Repository:", (target / "index.json").as_uri() if args.local else f"{RELEASES}/latest/download/index.json")


if __name__ == "__main__":
    main()
