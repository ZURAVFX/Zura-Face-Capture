"""GNM v4 tracking, temporal processing and export for a single continuous shot."""

import csv
import os
import shutil

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation, Slerp

from .media import FrameStream

FIELDS = {"identity": (253,), "expression": (383,), "rotations": (4, 3), "translation": (3,)}


def check_memory(progress):
    # Loading the 1.9 GB GMR graph and its CPU tensors peaked near 5.5 GiB in
    # the Windows worker. Allow paging when RAM is tight but commit is available.
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                    ("ram", ctypes.c_uint64), ("free", ctypes.c_uint64),
                    ("commit", ctypes.c_uint64), ("available", ctypes.c_uint64),
                    ("virtual", ctypes.c_uint64), ("unused", ctypes.c_uint64),
                    ("extended", ctypes.c_uint64)]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        if status.available < 5 * 1024**3:
            raise ValueError("Windows has less than 5 GB of available committed memory. "
                             "Close other applications or enable a system-managed page file and retry.")
        if status.free < 6 * 1024**3:
            progress(5, "Low available RAM. Closing other applications can speed up capture.")


def track(video, progress):
    check_memory(progress)
    from gnm.prediction.models import catalog
    from gnm.prediction.predictors import gmr, landmarks
    from gnm.prediction.predictors.backends.tflite import TFLiteOptions
    from gnm.prediction.predictors.core.camera import PinholeIntrinsics
    from gnm.prediction.predictors.detectors.iterative_detector import IterativeDetector
    from gnm.prediction.predictors.trackers.landmark_tracker import LandmarkTracker
    from gnm.shape import gnm_numpy as g

    shared = dict(version=g.GNMMajorVersion.V4, variant=g.GNMVariant.HEAD,
                  backend_options=TFLiteOptions(num_threads=min(os.cpu_count() or 4, 8)))
    progress(6, "Loading the facial landmarks model")
    lm = landmarks.LandmarkModel.from_remote(**shared, preset=catalog.LandmarkModelPreset.EDGE_XXS)
    tracker = LandmarkTracker(model=lm, detector=IterativeDetector(model=lm),
                              num_frames_for_past_percentile=30, num_frames_for_future_percentile=30)
    boxes = tracker.track_in_video(FrameStream(video, progress))[0].boxes
    # IterativeDetector can propose a box on empty footage. Filter uncertain and tiny results.
    ids = np.array([i for i, b in enumerate(boxes)
                    if b is not None and b.confidence >= .96 and min(b.size) >= 30], dtype=np.int64)
    check_gaps(ids, video.count, float(video.fps))
    progress(31, "Loading the 1.9 GB GNM Head model")
    gm = gmr.GMRModel.from_remote(**shared, preset=catalog.GMRModelPreset.VIT_LARGE,
                                  signature="inference_with_camera_to_image")
    batch = max(1, min(8, 64 * 1024**2 // (video.width * video.height * 3)))
    calibration = PinholeIntrinsics.from_image_sizes([video.size])
    predictions = []
    images, rois = [], []
    done = 0
    for i, image in enumerate(FrameStream(video, None)):
        if i != ids[done]:
            continue
        images.append(image)
        rois.append(gm.roi_from_box(boxes[i]))
        done += 1
        if len(images) == batch or done == len(ids):
            camera = PinholeIntrinsics.from_image_sizes([video.size] * len(images))
            predictions.append(gm.predict_from_rois(images, rois, camera_to_image=camera.crop(rois)))
            images.clear()
            rois.clear()
            progress(32 + int(47 * done / len(ids)), f"Solving frame {done} of {len(ids)}")
        if done == len(ids):
            break
    return dict(ids=ids, fps=np.float64(video.fps), size=np.array(video.size),
                K=calibration.camera_to_image[0],
                **{key: np.concatenate([getattr(p, key) for p in predictions]) for key in FIELDS})


def check_gaps(ids, count, fps):
    if not len(ids):
        raise ValueError("No clear face found. Try a closer, well-lit single-person shot.")
    longest = int(np.diff(np.r_[-1, ids, count]).max() - 1)
    if len(ids) < .8 * count or longest > max(1, round(.33 * fps)):
        raise ValueError(f"Only {len(ids)} of {count} frames tracked reliably, with a gap of "
                         f"{longest} frames. Trim around the gap or crop closer to the performer.")


def validate(raw, video):
    ids = raw["ids"]
    if (ids.ndim != 1 or ids.dtype.kind not in "iu" or np.any(ids < 0)
            or np.any(ids >= video.count) or np.any(ids[1:] <= ids[:-1])
            or not np.array_equal(raw["size"], video.size)
            or not np.isclose(float(raw["fps"]), float(video.fps), atol=1e-6)
            or raw["K"].shape != (3, 3) or not np.isfinite(raw["K"]).all()):
        raise ValueError("The motion data does not match the video. Capture the shot again.")
    check_gaps(ids, video.count, float(video.fps))
    for name, shape in FIELDS.items():
        if raw[name].shape != (len(ids), *shape) or not np.isfinite(raw[name]).all():
            raise ValueError(f"Invalid {name} data. Capture the shot again.")


def refine(raw, count, smooth, intensity, mode):
    ids = raw["ids"]
    frames = np.arange(count, dtype=np.int64)

    def filt(x):
        return gaussian_filter1d(x, smooth, axis=0, mode="nearest") if smooth else x.copy()

    def points(x):
        if len(ids) != count:
            x = np.column_stack([np.interp(frames, ids, col) for col in x.T])
        return filt(x).astype(np.float32)

    def rotations(x):
        # Respect the axis-angle discontinuity near +/- pi. Filter hemisphere-aligned
        # quaternions, never the rotation vectors reported by GMR.
        r = Rotation.from_rotvec(x)
        if len(ids) == 1:
            return np.repeat(x, count, axis=0)
        if len(ids) != count:
            r = Slerp(ids, r)(frames.clip(ids[0], ids[-1]))
        q = r.as_quat()
        signs = np.where((q[1:] * q[:-1]).sum(axis=1) < 0, -1, 1)
        q[1:] *= np.cumprod(signs)[:, None]
        return Rotation.from_quat(filt(q)).as_rotvec().astype(np.float32)

    identity = (np.tile(np.median(raw["identity"], axis=0), (count, 1))
                if mode == "stable" else points(raw["identity"]))
    return dict(ids=frames, fps=raw["fps"], size=raw["size"], K=raw["K"],
                identity=identity, expression=points(raw["expression"]) * intensity,
                translation=points(raw["translation"]),
                rotations=np.stack([rotations(rot) for rot in raw["rotations"].swapaxes(0, 1)], axis=1))


def geometry(motion, directory, progress, video, valid, intensity=1.):
    from gnm.shape import gnm_numpy as g
    model = g.GNM.from_remote(version=g.GNMMajorVersion.V4, variant=g.GNMVariant.HEAD)
    count = len(motion["ids"])
    shape = (count, model.num_vertices, 3)
    if shutil.disk_usage(directory).free < np.prod(shape) * 8 + 64 * 1024**2:
        raise ValueError("Free more disk space to write the animated mesh.")
    # Disk-backed storage avoids holding the entire solved mesh in memory.
    scratch = directory / "vertices.bin"
    vertices = np.memmap(scratch, dtype=np.float32, mode="w+", shape=shape)
    try:
        for i in range(0, count, 16):
            batch = model(**{name: motion[name][i:i+16] for name in FIELDS})
            if not np.isfinite(batch).all():
                raise ValueError(f"Invalid mesh at frame {i + 1}.")
            vertices[i:i+16] = batch
            progress(82 + int(6 * min(count, i+16) / count), "Building the animated mesh")
        from .calibration import align
        from . import speech
        measurements = np.full((count,2),np.nan)
        K = align(model, vertices, video, motion, valid, progress, measurements)
        speech.save(directory, measurements, float(video.fps), intensity)
        materials = np.zeros(len(model.quads), dtype=np.int32)
        groups = ["mouth_sock", "gums", "tongue", "teeth", "eyes", "irises", "pupils"]
        for index, name in enumerate(groups, 1):
            materials[model.quad_indices_for_group(name)] = index
        np.savez(directory / "geometry.npz", verts=vertices, quads=model.quads, uv=model.quad_uvs,
                 mat=materials, cornea=model.vertex_group_indices("eye_exteriors"),
                 K=K, fps=motion["fps"], size=motion["size"])
    finally:
        del vertices
        scratch.unlink(missing_ok=True)


def expressions(motion, directory):
    from ai_edge_litert.interpreter import Interpreter
    from gnm.shape import gnm_numpy as g
    from gnm.shape.conversion.openxr.pca_to_openxr import (
        expression_mapper_metadata, eye_look_converter, model_loader,
    )
    # Use the same LiteRT runtime as the tracker. This fixed-batch model only accepts
    # one row at a time. Loading the entire TensorFlow runtime here delays every edit.
    version = g.GNMMajorVersion.V4
    bundle = model_loader.resolve_openxr_mapper_dir_from_remote(version)
    meta = expression_mapper_metadata.ExpressionMapperMetadata.from_json_file(bundle / "metadata.json")
    meta.validate_against(gnm_version=version, input_dimension=383, output_dimension=68)
    names = meta.output_expression_names
    model = Interpreter(model_content=(bundle / "model.tflite").read_bytes(), num_threads=1)
    model.allocate_tensors()
    source, = model.get_input_details()
    target, = model.get_output_details()
    values = np.empty((len(motion["ids"]), 68), dtype=np.float32)
    for i, row in enumerate(motion["expression"]):
        model.set_tensor(source["index"], row[None])
        model.invoke()
        values[i] = model.get_tensor(target["index"])[0]
    values = eye_look_converter.EyeLookConverter(names)(
        values, motion["rotations"][:, 2], motion["rotations"][:, 3])
    if (not names or len(names) != 68 or values.shape != (len(motion["ids"]), 68)
            or not np.isfinite(values).all()):
        raise ValueError("OpenXR conversion returned invalid controls.")
    with (directory / "OpenXR.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Frame", "Seconds", *names])
        for i, row in enumerate(values.clip(0, 1)):
            writer.writerow([i + 1, f"{i / motion['fps']:.6f}", *(f"{x:.6f}" for x in row)])
