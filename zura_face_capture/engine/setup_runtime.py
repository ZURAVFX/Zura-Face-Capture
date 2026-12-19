"""One-time Windows setup. Run with Blender's Python or any CPython 3.11+."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
UV = (
    "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip",
    "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f",
    {"uv.exe": "6f6a56ca3972fb9cee588969bb47ae8578c8a19e484eb3cb6bea3aeaca8f4646"},
)
FFMPEG = (
    "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
    "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
    {"ffmpeg.exe": "ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07",
     "ffprobe.exe": "df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08"},
)


def log(message):
    print(message, flush=True)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ensure_tools(directory, release):
    url, expected, files = release
    missing = []
    for name, sha in files.items():
        path = directory / name
        if path.exists():
            if digest(path) != sha:
                raise ValueError(f"Unexpected version of {path}. Choose a fresh installation folder.")
        else:
            missing.append(name)
    if not missing:
        return
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        archive = Path(tmp) / "bundle.zip"
        log(f"Downloading {url.rsplit('/', 1)[1]}")
        for attempt in range(3):
            try:
                with urlopen(Request(url, headers={"User-Agent": "ZuraFaceCapture-Setup"}),
                             timeout=120) as src, archive.open("wb") as dst:
                    while chunk := src.read(1024 * 1024):
                        dst.write(chunk)
                        if dst.tell() > 150 * 1024**2:
                            raise ValueError("Tool archive is larger than expected.")
                        if dst.tell() % (32 * 1024**2) == 0:
                            log(f"Downloaded {dst.tell() // 1024**2} MB")
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        if digest(archive) != expected:
            raise ValueError("Tool download failed SHA-256 verification. Try again.")
        with ZipFile(archive) as bundle:
            for name in missing:
                member, = [p for p in bundle.namelist() if p.rsplit("/", 1)[-1] == name]
                staged = Path(tmp) / name
                with bundle.open(member) as src, staged.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                if digest(staged) != files[name]:
                    raise ValueError(f"Verification failed for {name}.")
                staged.rename(directory / name)


def setup(target):
    if os.name != "nt" or os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() != "AMD64":
        raise ValueError("This build requires 64-bit Windows on an Intel or AMD computer.")
    tools = target / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    uv = tools / "uv.exe"
    python = target / ".venv" / "Scripts" / "python.exe"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "UV_", "PIP_", "VIRTUAL_ENV", "CONDA_"))}
    env.update(UV_PYTHON_INSTALL_DIR=str(target / "python"), UV_CACHE_DIR=str(target / "cache"),
               UV_PYTHON_BIN_DIR=str(tools), UV_NO_CONFIG="1", UV_NO_PROGRESS="1",
               PYTHONUTF8="1", PYTHONNOUSERSITE="1")

    def run(*args):
        subprocess.run(args, check=True, cwd=target, env=env, stdin=subprocess.DEVNULL,
                       stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)

    log("Preparing the local Zura Face Capture runtime")
    if not python.exists() and shutil.disk_usage(target).free < 2 * 1024**3:
        raise ValueError("Free at least 2 GB for the runtime and a further 2 GB for the models.")
    ensure_tools(tools, UV)
    if any((tools / name).exists() or not shutil.which(name, path=env["PATH"])
           for name in FFMPEG[2]):
        ensure_tools(tools, FFMPEG)
    env["PATH"] = str(tools) + os.pathsep + env["PATH"]
    if not python.exists():
        log("Installing private Python 3.12")
        run(uv, "python", "install", "--no-bin", "--no-registry", "3.12.16")
        run(uv, "venv", "--no-project", "--managed-python", "--no-python-downloads",
            "--python", "3.12.16", target / ".venv")
    else:
        cfg = target / ".venv" / "pyvenv.cfg"
        if not cfg.is_file() or str(target / "python").lower() not in cfg.read_text().lower():
            raise ValueError("This folder contains another Python environment. Choose a fresh folder.")
    log("Installing pinned capture packages")
    run(uv, "pip", "install", "--python", python, "--no-deps", "-r", ROOT / "engine" / "runtime.txt")
    run(python, "-I", "-c",
        "import cv2,numpy,scipy,moderngl; from gnm.prediction.predictors import gmr,landmarks; "
        "from ai_edge_litert.interpreter import Interpreter")
    log("Checking Google GNM models. Missing files will be downloaded.")
    run(python, "-I", "-u", ROOT / "compliance" / "verify_models.py", "--fetch")
    log("Zura Face Capture is ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    try:
        setup(parser.parse_args().target.expanduser().resolve())
    except Exception as exc:
        log(f"Setup failed. {exc}")
        sys.exit(1)
