"""Turn a local Zura take into an offline, self-contained Unreal import folder."""
from pathlib import Path
import csv
import json
import shutil

import numpy as np


def _channels():
    # Semantic mapping. Sides refer to the performer, never the image.
    pairs = {
        "brow_lowerer": "browDown", "cheek_puff": "mouthCheekBlow",
        "cheek_raiser": "eyeCheekRaise", "cheek_suck": "mouthCheekSuck",
        "dimpler": "mouthDimple", "eyes_closed": "eyeBlink",
        "eyes_look_down": "eyeLookDown", "eyes_look_left": "eyeLookLeft",
        "eyes_look_right": "eyeLookRight", "eyes_look_up": "eyeLookUp",
        "inner_brow_raiser": "browRaiseIn", "lid_tightener": "eyeLidPress",
        "lip_corner_depressor": "mouthCornerDepress", "lip_corner_puller": "mouthCornerPull",
        "lip_pressor": "mouthLipsPress", "lip_stretcher": "mouthStretch",
        "lower_lip_depressor": "mouthLowerLipDepress", "nose_wrinkler": "noseWrinkle",
        "outer_brow_raiser": "browRaiseOuter", "upper_lid_raiser": "eyeWiden",
        "upper_lip_raiser": "mouthUpperLipRaise",
    }
    mapping = {
        "jawOpen": "jaw_drop", "jawLeft": "jaw_sideways_left",
        "jawRight": "jaw_sideways_right", "jawFwd": "jaw_thrust",
        "mouthLeft": "mouth_left", "mouthRight": "mouth_right",
        "tongueOut": "tongue_out", "tongueLeft": "tongue_left",
        "tongueRight": "tongue_right", "tongueUp": "tongue_up", "tongueDown": "tongue_down",
    }
    for side in "LR":
        for src, dest in pairs.items():
            mapping[dest + side] = src + "_" + side.lower()
        for part, segment, source in [("Upper", "U", "t"), ("Lower", "D", "b")]:
            quad = segment + side
            mapping["jawChinRaise" + quad] = "chin_raiser_" + source
            mapping["mouthFunnel" + quad] = "lip_funneler_" + side.lower() + source
            mapping["mouthLipsPurse" + quad] = "lip_pucker_" + side.lower()
            mapping["mouthLipsTighten" + quad] = "lip_tightener_" + side.lower()
            mapping["mouthLipsTowards" + quad] = "lips_toward"
            mapping["mouth" + part + "LipRollIn" + side] = "lip_suck_" + side.lower() + source
    return {"CTRL_expressions_" + dst: src for dst, src in mapping.items()}


CHANNELS = _channels()


def _relative_head(rotations):
    from scipy.spatial.transform import Rotation
    # GNM Head v4 has identity neck/head bind orientations. Combine local
    # axis-angle samples before removing the first pose, so +/- pi is safe.
    world = Rotation.from_rotvec(rotations[:, 0]) * Rotation.from_rotvec(rotations[:, 1])
    delta = (world * world[0].inv()).as_matrix()
    # Camera x-right, y-down, z-away -> Face Archetype x-left (performer),
    # y-forward, z-up. Change basis on both sides to preserve handedness.
    basis = np.array([[1., 0., 0.], [0., 0., -1.], [0., -1., 0.]])
    q = Rotation.from_matrix(basis @ delta @ basis.T).as_quat()
    signs = np.where((q[1:] * q[:-1]).sum(axis=1) < 0., -1., 1.)
    q[1:] *= signs.cumprod()[:, None]
    return q


def _read_curves(path, n, fps):
    needed = set(CHANNELS.values())
    columns = {name: [] for name in needed}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames or []
        missing = (needed | {"Frame", "Seconds"}) - set(header)
        if missing or len(set(header)) != len(header):
            raise ValueError(f"Expected unique OpenXR headers. Missing {sorted(missing)}")
        for index, row in enumerate(reader):
            if None in row or None in row.values():
                raise ValueError(f"Incorrect OpenXR column count at sample {index + 1}")
            if int(row["Frame"]) != index + 1 or not abs(float(row["Seconds"]) - index / fps) <= 2e-6:
                raise ValueError(f"OpenXR timing differs from motion at sample {index + 1}")
            for name in needed:
                v = float(row[name])
                if not 0.0 <= v <= 1.0:
                    raise ValueError(f"Invalid {name} at frame {index + 1}")
                columns[name].append(v)
    if len(columns["jaw_drop"]) != n:
        raise ValueError("OpenXR and motion sample counts differ")
    return {dst: columns[src] for dst, src in CHANNELS.items()}


def export(take_dir):
    """Write an Unreal editor script, instructions and data. Return the directory."""
    take = Path(take_dir)
    with np.load(take / "motion.npz", allow_pickle=False) as data:
        fps = float(data["fps"])
        rot = np.asarray(data["rotations"], dtype=np.float64)
        if rot.ndim != 3 or rot.shape[1:] != (4, 3) or not len(rot) or not np.isfinite(rot).all():
            raise ValueError("Expected a non-empty set of finite GNM v4 head rotations")
        if not 1 <= fps <= 120 or not np.array_equal(data["ids"], np.arange(len(rot))):
            raise ValueError("Expected a continuous take at 1 to 120 fps")
    curves = _read_curves(take / "OpenXR.csv", len(rot), fps)
    payload = {
        "format": "zuravfx.metahuman.1", "fps": fps, "frames": len(rot),
        "curves": curves, "head_xyzw": _relative_head(rot).round(9).tolist(),
    }
    target = take / "MetaHuman"
    target.mkdir(exist_ok=True)
    for name in ("Import_Zura.py", "README.md"):
        shutil.copyfile(Path(__file__).with_name(name), target / name)
    (target / "Performance.json").write_text(
        json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return target
