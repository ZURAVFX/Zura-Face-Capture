"""Zura Face Capture | Run from Unreal Editor after reviewing this script."""
import json
import math
import re
from pathlib import Path

import unreal as ue


# Select a face skeletal mesh or Face Archetype skeleton in the Content Browser.
# Otherwise the importer looks here. Change for a non-standard project layout.
SKELETON = "/Game/MetaHumans/Common/Face/Face_Archetype_Skeleton"
DESTINATION = "/Game/Zura/FaceCapture"
INCLUDE_HEAD_VARIANT = True


def _read(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != "zuravfx.metahuman.1":
        raise ValueError("Unsupported Zura take")
    frames, fps = data["frames"], data["fps"]
    if type(frames) is not int or not 1 <= frames <= 1000000 or not 1 <= fps <= 120:
        raise ValueError("Invalid take length or sample rate")
    curves = data["curves"]
    if not curves or len(curves) > 300:
        raise ValueError("Invalid curve count")
    for name, weights in curves.items():
        if (not re.fullmatch(r"CTRL_expressions_[a-zA-Z0-9]+", name) or
                len(weights) != frames or not all(0 <= value <= 1 for value in weights)):
            raise ValueError("Invalid performance curve " + name)
    if len(data["head_xyzw"]) != frames or not all(
            len(q) == 4 and abs(sum(x*x for x in q) - 1) < 1e-5 for q in data["head_xyzw"]):
        raise ValueError("Invalid head rotation keys")
    return data


def _target(data):
    selected = [a for a in ue.EditorUtilityLibrary.get_selected_assets()
                if isinstance(a, (ue.SkeletalMesh, ue.Skeleton))]
    if len(selected) > 1:
        raise RuntimeError("Select just one MetaHuman face mesh or face skeleton")
    mesh = selected[0] if selected and isinstance(selected[0], ue.SkeletalMesh) else None
    if mesh:
        skeleton = mesh.get_editor_property("skeleton")
    elif selected:
        skeleton = selected[0]
    else:
        skeleton = ue.load_asset(SKELETON)
    if not skeleton:
        raise RuntimeError("Select a MetaHuman face skeletal mesh in the Content Browser and try again")
    known = {str(k) for k in skeleton.get_curve_meta_data_names()}
    missing = set(data["curves"]) - known
    if missing:
        raise RuntimeError("Select a compatible Face Archetype skeleton. Missing controls include "
                           + ", ".join(sorted(missing)[:3]))
    return skeleton, mesh


def _track_head(sequence, controller, skeleton, samples, quats, times):
    ref = skeleton.get_reference_pose()
    local = ref.get_ref_bone_pose("head")
    world = ref.get_ref_bone_pose("head", ue.AnimPoseSpaces.WORLD).rotation
    # Conjugate component-space motion into the bone's resting local space.
    keys = []
    rotations = []
    for left, right, mix in samples:
        a, b = quats[left], quats[right]
        q = ue.Quat(*[x + mix * (y - x) for x, y in zip(a, b)]).normalized()
        delta = (world.inversed() * q * world).normalized()
        keys.append((local.rotation * delta).normalized())
        rotations.append(delta.rotator())
    # MetaHuman face post-process blueprints can override the head bone.
    # Provide their dedicated IK controls as well, where supported.
    known = {str(k) for k in skeleton.get_curve_meta_data_names()}
    if {"HeadControlSwitch", "HeadYaw", "HeadPitch", "HeadRoll"} <= known:
        for channel in ("Yaw", "Pitch", "Roll", "ControlSwitch"):
            name = "Head" + channel
            values = ([1.] * len(times) if channel == "ControlSwitch"
                      else [getattr(r, channel.lower()) for r in rotations])
            ue.AnimationLibrary.add_curve(sequence, name)
            ue.AnimationLibrary.add_float_curve_keys(sequence, name, times, values)
    if not controller.add_bone_curve("head", False):
        raise RuntimeError("Failed to add head track")
    if not controller.set_bone_track_keys("head", [local.translation] * len(keys),
                                          keys, [local.scale3d] * len(keys), False):
        raise RuntimeError("Failed to set head keys")


def _create(data, skeleton, mesh, stem, include_head):
    tools = ue.AssetToolsHelpers.get_asset_tools()
    _, asset_name = tools.create_unique_asset_name(DESTINATION + "/" + stem, "")
    factory = ue.AnimSequenceFactory()
    factory.set_editor_property("target_skeleton", skeleton)
    sequence = tools.create_asset(asset_name, DESTINATION, ue.AnimSequence, factory)
    if not sequence:
        raise RuntimeError("Could not create sequence for " + stem)
    if mesh:
        sequence.set_preview_skeletal_mesh(mesh)
    # Unreal 5.8 uses the project default compression rate. Keep the controller
    # and target rates identical, sampling the performance at physical time.
    rate = sequence.data_model_interface.get_frame_rate()
    hz = rate.numerator / rate.denominator
    fps, count = data["fps"], data["frames"]
    length = max(1, math.ceil(count * hz / fps - 1e-7))
    samples = []
    for index in range(length + 1):
        pos = min(index * fps / hz, count - 1)
        left = int(pos)
        samples.append((left, min(left + 1, count - 1), pos - left))
    times = [i / hz for i in range(length + 1)]
    api = ue.AnimationLibrary
    controller = sequence.controller
    controller.open_bracket("Zura Face Capture", False)
    try:
        controller.set_number_of_frames(ue.FrameNumber(value=length), False)
        for name, weights in data["curves"].items():
            values = [weights[a] + alpha * (weights[b] - weights[a]) for a, b, alpha in samples]
            api.add_curve(sequence, name)
            api.add_float_curve_keys(sequence, name, times, values)
        if include_head:
            _track_head(sequence, controller, skeleton, samples, data["head_xyzw"], times)
    finally:
        controller.close_bracket(False)
    for name in data["curves"]:
        got_times, values = api.get_float_keys(sequence, name)
        if len(values) != len(samples) or abs(got_times[-1] - times[-1]) > 1e-4:
            raise RuntimeError("Unreal did not store the expected keys for " + name)
    if not ue.EditorAssetLibrary.save_loaded_asset(sequence, only_if_is_dirty=False):
        raise RuntimeError("Could not save " + sequence.get_path_name())
    ue.log(f"Zura Face Capture | Saved {sequence.get_path_name()} | "
           f"{len(data['curves'])} curves, {length} frames at {hz:g} fps")
    return sequence


def main():
    here = Path(__file__).resolve().parent
    data = _read(here / "Performance.json")
    skeleton, mesh = _target(data)
    stem = "ZFC_" + (re.sub(r"[^a-zA-Z0-9]+", "_", here.parent.name).strip("_")[:44] or "Take")
    assets = [_create(data, skeleton, mesh, stem + "_Face", False)]
    if INCLUDE_HEAD_VARIANT:
        assets.append(_create(data, skeleton, mesh, stem + "_FaceHead", True))
    return assets


if __name__ == "__main__":
    main()

