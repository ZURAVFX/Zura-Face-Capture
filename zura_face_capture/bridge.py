# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Take IO and animation shared by Blender's extension and batch exporter."""
import csv
import json
import math
from pathlib import Path

import bpy
import numpy as np

PALETTE = (
    ("Clay", (.18, .30, .82)),
    ("Mouth", (.009, .014, .045)),
    ("Gums", (.05, .08, .24)),
    ("Tongue", (.12, .16, .35)),
    ("Teeth", (.56, .73, .92)),
    ("Eyes", (.54, .70, .90)),
    ("Iris", (.02, .09, .23)),
    ("Pupil", (.004, .011, .036)),
)


def read_take(directory):
    """Read only numeric data. Never unpickle an imported capture."""
    directory = Path(directory)
    with np.load(directory / "geometry.npz", allow_pickle=False) as a:
        data = {k: a[k] for k in ("verts", "quads", "uv", "mat", "cornea", "size", "fps", "K")}
    v, q, uv, mat = (data[k] for k in ("verts", "quads", "uv", "mat"))
    if v.ndim != 3 or not v.size or v.shape[2] != 3 or not np.isfinite(v).all():
        raise ValueError("Invalid or missing capture frames")
    if (q.ndim != 2 or q.shape[1] != 4 or not len(q) or q.dtype.kind not in "iu"
            or q.min() < 0 or q.max() >= v.shape[1]
            or np.any(np.diff(np.sort(q, axis=1), axis=1) == 0)):
        raise ValueError("Invalid mesh topology")
    if uv.shape != (len(q), 4, 2) or not np.isfinite(uv).all():
        raise ValueError("Invalid UV coordinates")
    if mat.shape != (len(q),) or mat.dtype.kind not in "iu" or mat.min() < 0 or mat.max() >= len(PALETTE):
        raise ValueError("Invalid mesh material indices")
    if (data["size"].shape != (2,) or not np.all(data["size"] > 0)
            or data["K"].shape != (3, 3) or not np.isfinite(data["K"]).all()
            or data["K"][0, 0] <= 0 or not 0 < float(data["fps"]) <= 32767):
        raise ValueError("Invalid camera or frame rate")
    motion = directory / "motion.npz"
    if motion.exists():
        with np.load(motion, allow_pickle=False) as raw:
            if len(raw["ids"]) != len(v) or not math.isclose(float(raw["fps"]), float(data["fps"]), rel_tol=1e-5):
                raise ValueError("Motion and geometry have different durations or frame rates")
    # Opaque Workbench / FBX corneas hide both irises. Keep the inner eye surfaces.
    keep = ~np.isin(q, data["cornea"]).any(axis=1)
    if not keep.any():
        raise ValueError("No visible geometry in capture")
    used, remapped = np.unique(q[keep].ravel(), return_inverse=True)
    verts = np.ascontiguousarray(v[:, used][:, :, (0, 2, 1)], dtype=np.float32)
    verts[:, :, 2] *= -1
    data.update(verts=verts, quads=remapped.reshape(-1, 4), uv=uv[keep], mat=mat[keep])
    data["directory"] = str(directory.resolve())
    return data


def import_mesh(collection, data, start=1, step=1.0):
    """Relative keys keep morph animation compatible with Blender's FBX exporter."""
    verts = data["verts"]
    mesh = bpy.data.meshes.new("Zura | GNM Head")
    obj = bpy.data.objects.new("Zura | Face Capture", mesh)
    collection.objects.link(obj)
    try:
        mesh.from_pydata(verts[0].tolist(), [], data["quads"].tolist())
        mesh.update()
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
        for label, colour in PALETTE:
            mat = bpy.data.materials.new("Zura | " + label)
            mat.diffuse_color = (*colour, 1)
            mat.roughness = .52
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", np.asarray(data["mat"], dtype=np.int32))
        mesh.uv_layers.new(name="GNM UV").data.foreach_set("uv", data["uv"].astype(np.float32).ravel())
        obj.shape_key_add(name="Basis", from_mix=False)
        for i in range(1, len(verts)):
            key = obj.shape_key_add(name=f"Sample {i+1:05d}", from_mix=False)
            key.data.foreach_set("co", verts[i].ravel())
            for j in range(i-1, min(i+2, len(verts))):
                key.value = float(i == j)
                key.keyframe_insert("value", frame=start + j*step)
            key.value = 0.0
        linear_keys(mesh.shape_keys)
        obj["zura_fps"] = float(data["fps"])
        obj["zura_samples"] = len(verts)
        obj["zura_start"] = start
        obj["zura_end"] = start + (len(verts)-1)*step
        if data.get("directory") and (Path(data["directory"])/"OpenXR.csv").is_file():
            obj["zura_take"] = data["directory"]
        return obj
    except Exception:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        raise


def linear_keys(keys):
    if not keys.animation_data or not keys.animation_data.action:
        return
    action = keys.animation_data.action
    action.name = "Zura | Facial performance"
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for point in curve.keyframe_points:
                        point.interpolation = "LINEAR"


def camera_for(collection, data):
    camera = bpy.data.cameras.new("Zura | Source lens")
    obj = bpy.data.objects.new("Zura | Source framing", camera)
    collection.objects.link(obj)
    obj.rotation_euler.x = math.pi / 2
    camera.clip_start = .002
    camera.display_size = .05
    camera.passepartout_alpha = .93
    width, height = map(int, data["size"])
    camera.shift_x = (width / 2 - float(data["K"][0, 2])) / width
    camera.shift_y = (float(data["K"][1, 2]) - height / 2) / width
    obj["zura_resolution"] = [width, height]
    camera.sensor_fit = "HORIZONTAL"
    camera.lens = float(data["K"][0, 0]) * camera.sensor_width / int(data["size"][0])
    return obj


def fit_camera(area, data):
    """Fit a new demo's source frame inside the visible viewport and sidebar."""
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    if not region or region.width < 10 or region.height < 10:
        return
    width, height = map(int, data["size"])
    side = sum(r.width for r in area.regions if r.type == "UI" and r.width > 1)
    space = area.spaces.active
    if space.region_3d is None:
        return
    fraction = .89 * min(
        max(1, region.width - side) / width, region.height / height
    ) * max(width, height) / max(region.width, region.height)
    space.region_3d.view_camera_zoom = 50 * (2*math.sqrt(fraction) - math.sqrt(2))
    space.region_3d.view_camera_offset = (side/(2*region.width*fraction), 0)


def set_rate(scene, fps):
    scene.render.fps = max(1, round(fps))
    scene.render.fps_base = scene.render.fps / fps


def scene_rate(scene):
    return scene.render.fps / scene.render.fps_base


def channels(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        if header[:2] != ["Frame", "Seconds"] or len(header) < 3 or len(set(header)) != len(header):
            raise ValueError("Expected Frame, Seconds and named OpenXR channels")
        table = np.asarray(list(reader), dtype=np.float64)
    if (table.ndim != 2 or table.shape[1] != len(header) or not len(table)
            or not np.isfinite(table).all() or np.any(np.diff(table[:, 1]) <= 0)):
        raise ValueError("OpenXR.csv contains missing values or invalid timing")
    if len(table) > 3600:
        raise ValueError("Split the take into clips of at most 3,600 samples")
    return table[:, 1] - table[0, 1], dict(zip(header[2:], table[:, 2:].T))


def normalise(name):
    return "".join(c.lower() for c in name if c.isalnum())


def arkit(source):
    """Approximate ARKit equivalents. Keep only channels with defensible sources."""
    result = {}
    def mean(*names):
        return np.mean([source[k] for k in names], axis=0)

    for k, value in source.items():
        result[normalise(k)] = value
    for target, key in {
        "jawOpen": "jaw_drop", "jawLeft": "jaw_sideways_left", "jawRight": "jaw_sideways_right",
        "jawForward": "jaw_thrust", "tongueOut": "tongue_out", "mouthClose": "lips_toward",
        "mouthLeft": "mouth_left", "mouthRight": "mouth_right"
    }.items():
        if key in source:
            result[normalise(target)] = source[key]
    for target, names in {
        "browInnerUp": ("inner_brow_raiser_l", "inner_brow_raiser_r"),
        "cheekPuff": ("cheek_puff_l", "cheek_puff_r"),
        "mouthPucker": ("lip_pucker_l", "lip_pucker_r"),
        "mouthRollLower": ("lip_suck_lb", "lip_suck_rb"),
        "mouthRollUpper": ("lip_suck_lt", "lip_suck_rt"),
        "mouthFunnel": ("lip_funneler_lb", "lip_funneler_lt", "lip_funneler_rb", "lip_funneler_rt")
    }.items():
        if all(k in source for k in names):
            result[normalise(target)] = mean(*names)
    for suffix, side, inside, outside in (("l", "Left", "right", "left"), ("r", "Right", "left", "right")):
        for target, key in {
            "eyeBlink": "eyes_closed", "eyeLookDown": "eyes_look_down", "eyeLookUp": "eyes_look_up",
            "eyeLookIn": "eyes_look_" + inside, "eyeLookOut": "eyes_look_" + outside,
            "eyeSquint": "lid_tightener", "eyeWide": "upper_lid_raiser",
            "mouthSmile": "lip_corner_puller", "mouthFrown": "lip_corner_depressor",
            "mouthDimple": "dimpler", "mouthStretch": "lip_stretcher", "mouthPress": "lip_pressor",
            "mouthLowerDown": "lower_lip_depressor", "mouthUpperUp": "upper_lip_raiser",
            "cheekSquint": "cheek_raiser", "browDown": "brow_lowerer", "browOuterUp": "outer_brow_raiser",
            "noseSneer": "nose_wrinkler"
        }.items():
            src = key + "_" + suffix
            if src in source:
                result[normalise(target+side)] = result[normalise(target+suffix)] = source[src]
    return result


def mapping(target, source, custom=None, profile="AUTO", allow_empty=False):
    from . import profiles
    keys = target.data.shape_keys if target and target.type == "MESH" else None
    if not keys or not keys.use_relative:
        raise ValueError("Choose a character mesh with relative shape keys")
    available = arkit(source)
    names = [k.name for k in keys.key_blocks[1:]]
    pairs = profiles.resolve(names, profile, source, available)
    if custom:
        spec = custom if isinstance(custom, dict) else json.loads(Path(custom).read_text(encoding="utf-8-sig"))
        if not isinstance(spec, dict):
            raise ValueError("Use a JSON object mapping target keys to OpenXR channels")
        for name, field in spec.items():
            if name not in names or not isinstance(field, str) or field not in source:
                raise ValueError(f"Unknown shape key or OpenXR channel in mapping for {name}")
            pairs[name] = source[field]
    if not pairs and not allow_empty:
        if profile == "MH" or any("facial_" in k.lower() for k in names):
            raise ValueError("MetaHuman needs baked CTRL_expressions or ARKit keys. Raw RigLogic correctives need preparation.")
        raise ValueError("No matching expressions. Check the profile, export facial shapes or supply a JSON map")
    return pairs


def animate_keys(obj, seconds, pairs, fps, start, gain):
    """Use Blender's slotted Actions. Fill each F-curve in one operation."""
    keys = obj.data.shape_keys
    keys.animation_data_clear()
    action = bpy.data.actions.new("Zura | " + obj.name)
    try:
        slot = action.slots.new(id_type='KEY', name=keys.name)
        strip = action.layers.new("Facial performance").strips.new(type='KEYFRAME')
        curves = strip.channelbags.new(slot).fcurves
        coords = np.empty((len(seconds), 2), dtype=np.float32)
        coords[:, 0] = start + seconds * fps
        for name, values in pairs.items():
            block = keys.key_blocks[name]
            block.mute = False
            curve = curves.new(block.path_from_id("value"), index=0)
            coords[:, 1] = np.clip(values * gain, block.slider_min, block.slider_max)
            curve.keyframe_points.add(len(seconds))
            curve.keyframe_points.foreach_set("co", coords.ravel())
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
            curve.update()
        animation = keys.animation_data_create()
        animation.action = action
        animation.action_slot = slot
        obj["zura_channels"] = len(pairs)
        obj["zura_start"] = int(start)
        obj["zura_end"] = float(coords[-1, 0])
    except Exception:
        bpy.data.actions.remove(action, do_unlink=True)
        raise


def retarget(collection, target, seconds, pairs, fps, start, gain):
    """Animate a separate character copy, preserving the original drivers and actions."""
    obj = target.copy()
    obj.data = target.data.copy()
    for prop in ("zura_group", "zura_member", "zura_driver", "zura_folder"):
        if prop in obj:
            del obj[prop]
    obj.name = target.name + " | Zura"
    collection.objects.link(obj)
    try:
        animate_keys(obj, seconds, pairs, fps, start, gain)
        return obj
    except Exception:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        raise
