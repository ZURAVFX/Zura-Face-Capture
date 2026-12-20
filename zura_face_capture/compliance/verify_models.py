"""Verify the local Google GNM 4.0 HTTP cache or download missing files on request."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import time
from urllib.request import Request, urlopen


MANIFEST = Path(__file__).with_name("models.json")
CHUNK = 1024 * 1024
SPEECH = {
    "cache": "prediction", "path": "zura/face_landmarker_v1.task",
    "url": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
    "bytes": 3758596, "sha256": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
}


def cache_roots():
    # Mirrors Google GNM 3.0.0. A GNM_CACHE_DIR override points directly
    # to the shape cache. With XDG defaults the predictors are its siblings.
    gnm = os.getenv("GNM_CACHE_DIR")
    base = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "gnm"
    models = Path(gnm) if gnm else base / "models"
    prediction = Path(os.getenv("GNM_PREDICTION_CACHE_DIR") or
                      ((models if gnm else base) / "prediction"))
    return {"models": models, "prediction": prediction}


def local_path(roots, item):
    relative = PurePosixPath(item["path"])
    if relative.is_absolute() or ".." in relative.parts or any(
            ch in item["path"] for ch in ("\\", ":")):
        raise ValueError("Invalid relative path in model manifest")
    return roots[item["cache"]] / relative


def matches(path, item):
    if not path.is_file() or path.stat().st_size != item["bytes"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"]


def fetch(path, item):
    """Stream a pinned file into a sibling temp file. Never replace a user's file."""
    url = item["url"]
    if not url.startswith("https://huggingface.co/google/") and item != SPEECH:
        raise ValueError("Unexpected URL in model manifest")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".zura-",
                                     delete=False) as fp:
        tmp = Path(fp.name)
    try:
        for attempt in range(3):
            try:
                req = Request(url, headers={"User-Agent": "ZuraFaceCapture-Setup"})
                with urlopen(req, timeout=120) as response, tmp.open("wb") as fp:
                    total = 0
                    digest = hashlib.sha256()
                    while block := response.read(CHUNK):
                        total += len(block)
                        if total > item["bytes"]:
                            raise ValueError("Downloaded file larger than expected")
                        fp.write(block)
                        digest.update(block)
                        if total % (128 * CHUNK) == 0:
                            print(f"  {total * 100 // item['bytes']}%", flush=True)
                    if total != item["bytes"] or digest.hexdigest() != item["sha256"]:
                        raise ValueError("Downloaded file failed SHA-256 verification")
                break
            except (OSError, ValueError) as exc:
                if attempt == 2:
                    raise
                print(f"  Download interrupted ({type(exc).__name__}). Retrying...", flush=True)
                time.sleep(2 ** attempt)
        try:
            if os.name == "nt":
                tmp.rename(path)
            else:
                os.link(tmp, path)
        except FileExistsError:
            if not matches(path, item):
                raise
    finally:
        tmp.unlink(missing_ok=True)


def verify_all(download=False):
    records = json.loads(MANIFEST.read_text("utf-8"))
    records.append(SPEECH)
    roots = cache_roots()
    failed = 0
    for i, item in enumerate(records, start=1):
        path = local_path(roots, item)
        print(f"[{i}/{len(records)}] {item['path']}", flush=True)
        try:
            if path.exists():
                if not matches(path, item):
                    print(f"  Mismatch. Existing file left untouched: {path}", flush=True)
                    failed += 1
            elif download:
                print(f"  Downloading {item['bytes']:,} bytes from Google",
                      flush=True)
                fetch(path, item)
            else:
                print(f"  Missing: {path}", flush=True)
                failed += 1
        except (OSError, ValueError) as exc:
            print(f"  {type(exc).__name__}: {exc}", flush=True)
            failed += 1
            if download:
                break
    if failed:
        print("Model verification failed. Check disk space and network access. "
              "For a mismatch, keep your original files and select a fresh GNM_CACHE_DIR.")
        return 1
    print(f"Verified {len(records)} files ({sum(r['bytes'] for r in records):,} bytes).")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true",
                        help="Download missing files from pinned Hugging Face revisions (~2 GB).")
    raise SystemExit(verify_all(parser.parse_args().fetch))
