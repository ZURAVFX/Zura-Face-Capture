"""Run from the application directory with python -m engine."""

import argparse
from contextlib import contextmanager, redirect_stdout
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import traceback
import zipfile

from . import MAX_FRAMES, media


def report(progress, message, **extra):
    print(json.dumps(dict(progress=progress, message=message, **extra)), file=sys.__stdout__, flush=True)


def offline(event, args):
    # Installed only inside the spawned solver, never in Blender's own process.
    # The pinned GNM loaders use urllib to fill missing cache entries.
    if event in ("urllib.Request", "socket.connect"):
        raise RuntimeError("A model is missing from the local cache. Allow online access for "
                           "Setup, verify the models and retry.")


def verify_cache(reprocess):
    from compliance import verify_models
    roots = verify_models.cache_roots()
    report(2, "Checking local model files")
    for item in json.loads(verify_models.MANIFEST.read_text(encoding="utf8")):
        if reprocess and item["cache"] == "prediction":
            continue
        if not verify_models.matches(verify_models.local_path(roots, item), item):
            raise ValueError(f"Missing or changed model: {item['path']}. Run Setup with online "
                             "access enabled to check the local cache.")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def options():
    parser = Parser(description="Track a single performer locally with Zura Face Capture.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Local video file")
    source.add_argument("--reprocess", action="store_true", help="Adjust an existing take without retracking")
    parser.add_argument("--output", type=Path, required=True, help="Take folder")
    parser.add_argument("--identity", choices=("stable", "dynamic"), default="stable")
    parser.add_argument("--smooth", type=float, default=.85, help="Temporal smoothing in frames (0 to 5)")
    parser.add_argument("--intensity", type=float, default=1, help="Expression gain (0 to 2)")
    parser.add_argument("--start", type=float, default=0, help="First frame time in seconds")
    parser.add_argument("--duration", type=float, default=0, help="Duration in seconds, 0 through end")
    args = parser.parse_args()
    for name, limit in (("smooth", 5), ("intensity", 2), ("start", math.inf), ("duration", math.inf)):
        value = getattr(args, name)
        if not math.isfinite(value) or not 0 <= value <= limit:
            raise ValueError(f"Invalid --{name} value.")
    if args.reprocess and (args.start or args.duration):
        raise ValueError("Use a new take to change the source frame range.")
    return args


@contextmanager
def take_lock(take):
    # The OS releases this lock on cancellation, including forced process termination.
    with (take / ".capture.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another capture is writing this take.") from exc
        yield


def commit(stage, take):
    files = [p for p in stage.iterdir() if p.is_file()]
    files.sort(key=lambda p: p.name == "capture.json")
    backup = stage / "previous"
    backup.mkdir()
    updated = []
    try:
        for src in files:
            dst = take / src.name
            if dst.is_dir():
                raise ValueError(f"A directory is blocking {src.name}.")
            if dst.exists():
                dst.replace(backup / src.name)
            updated.append(dst)
            src.replace(dst)
    except Exception:
        for dst in reversed(updated):
            prev = backup / dst.name
            if prev.exists():
                prev.replace(dst)
            else:
                dst.unlink(missing_ok=True)
        raise


def solve(args, stage, take):
    import numpy as np
    from . import solver
    if args.reprocess:
        video = media.probe(take / "source.mp4")
        if not 1 <= video.count <= MAX_FRAMES:
            raise ValueError("The take has an invalid frame count.")
        src = take / "raw_motion.npz"
        if not src.is_file():
            raise ValueError("No raw motion found. Open a completed take or run a new capture.")
        with zipfile.ZipFile(src) as archive:
            if sum(f.file_size for f in archive.infolist()) > 32 * 1024**2:
                raise ValueError("Unexpected raw motion file size.")
        with np.load(src, allow_pickle=False) as data:
            raw = {k: data[k] for k in (*solver.FIELDS, "ids", "size", "fps", "K")}
        meta = take / "capture.json"
        previous = json.loads(meta.read_text(encoding="utf8")) if meta.exists() else {}
        start = previous.get("start", 0)
    else:
        if any((take / name).exists() for name in ("source.mp4", "motion.npz", "raw_motion.npz",
                                                    "geometry.npz", "OpenXR.csv", "capture.json")):
            raise ValueError("Choose a fresh take folder, or reprocess this capture.")
        video = media.prepare(args.input.resolve(), stage / "source.mp4", args.start, args.duration)
        raw = solver.track(video, report)
        np.savez(stage / "raw_motion.npz", **raw)
        start = args.start
    solver.validate(raw, video)
    missing = np.setdiff1d(np.arange(video.count), raw["ids"])
    if len(missing):
        report(79, f"Filling {len(missing)} missing frames. Review the motion at these points.")
    report(80, "Applying expression and motion controls")
    motion = solver.refine(raw, video.count, args.smooth, args.intensity, args.identity)
    np.savez(stage / "motion.npz", **motion)
    solver.geometry(motion, stage, report, video, raw['ids'], args.intensity)
    report(94, "Mapping 68 OpenXR facial controls")
    solver.expressions(motion, stage)
    metadata = dict(schema=1, frames=video.count, fps=float(video.fps), fps_ratio=str(video.fps),
                    width=video.width, height=video.height, audio=video.audio,
                    start=start, duration=video.count / float(video.fps),
                    tracked=len(raw["ids"]), interpolated_frames=(missing + 1).tolist(),
                    smooth=args.smooth, intensity=args.intensity, identity=args.identity,
                    model="GNM v4", landmarks="edge_xxs", regressor="vit_large",
                    gmr_device=previous.get("gmr_device", "Unrecorded") if args.reprocess else str(raw["gmr_device"]))
    (stage / "capture.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    commit(stage, take)


def main():
    args = options()
    if os.getenv("ZURA_FACE_OFFLINE") == "1":
        sys.addaudithook(offline)
    take = args.output.resolve()
    if args.reprocess and not take.is_dir():
        raise ValueError("Choose a completed take folder.")
    take.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
    report(1, "Reading saved motion" if args.reprocess else "Preparing the selected footage")
    with take_lock(take), tempfile.TemporaryDirectory(dir=take, prefix=".solve-") as stage:
        with redirect_stdout(sys.stderr):
            if os.getenv("ZURA_FACE_OFFLINE") == "1":
                verify_cache(args.reprocess)
            solve(args, Path(stage), take)
    report(96, "Saving the capture and facial curves")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        message = str(exc) or type(exc).__name__
        if isinstance(exc, MemoryError):
            message = "Out of memory. Close other applications, trim the shot or use a smaller video."
        report(0, message, error=True)
        sys.exit(1)
