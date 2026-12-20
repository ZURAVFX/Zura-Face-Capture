# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit local controls for armatures. A map never supplies an RNA path or code."""
from dataclasses import dataclass
import math

import bpy
from mathutils import Euler
import numpy as np


@dataclass(frozen=True)
class Control:
    owner: int
    bone: str
    path: str
    index: int
    channel: str
    scale: float
    values: np.ndarray


def load(spec, target, source):
    """Validate every entry against the source rig before creating a duplicate."""
    rows = spec.get("bones") if isinstance(spec, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Supply a JSON object with a non-empty bones list")
    if not target or target.type != 'ARMATURE':
        raise ValueError("Choose an armature for a bone map")
    mappings = []
    for n, row in enumerate(rows, 1):
        error = f"Bone map entry {n}: "
        if not isinstance(row, dict):
            raise ValueError(error + "expected a JSON object")
        name, channel = row.get('bone', ''), row.get('channel')
        path, factor = row.get('path'), row.get('scale', 1.0)
        if not isinstance(name, str) or (name and name not in target.pose.bones):
            raise ValueError(error + f"unknown bone {name!r}")
        if not isinstance(channel, str) or channel not in source:
            raise ValueError(error + f"unknown OpenXR channel {channel!r}")
        if type(factor) not in (int, float) or not math.isfinite(factor):
            raise ValueError(error + "scale must be a finite number")
        bone = target.pose.bones[name] if name else None
        prefix = bone.path_from_id() if bone else ''
        if path == "property":
            prop = row.get("property")
            if not isinstance(prop, str) or not isinstance((bone or target).get(prop), float):
                raise ValueError(error + f"expected an existing float property {prop!r}")
            field = '["' + bpy.utils.escape_identifier(prop) + '"]'
            index = 0
            option = "property"
        elif bone and path in ("location", "rotation_euler", "scale"):
            axis = row.get("axis")
            if axis not in ("X", "Y", "Z"):
                raise ValueError(error + "choose axis X, Y or Z")
            if path == "rotation_euler":
                path = {"QUATERNION": "rotation_quaternion",
                        "AXIS_ANGLE": "rotation_axis_angle"}.get(bone.rotation_mode, path)
            field = "." + path
            index = "XYZ".index(axis)
            option = "axis"
        else:
            raise ValueError(error + "choose a local bone transform or property")
        extra = row.keys() - {"bone", "path", "channel", "scale", option}
        if extra:
            raise ValueError(error + f"unexpected field {sorted(extra)[0]!r}")
        full = prefix + field
        if target.animation_data and any(
                not d.mute and d.data_path == full and
                (d.array_index == index or path in ('rotation_quaternion', 'rotation_axis_angle'))
                for d in target.animation_data.drivers):
            raise ValueError(error + f"{full} already has a driver. Map its input control instead")
        values = np.asarray(source[channel], dtype=np.float64)
        if values.ndim != 1 or not values.size or not np.isfinite(values).all():
            raise ValueError(error + "expected a finite channel of samples")
        mappings.append(Control(target.as_pointer(), name, full, index, channel, factor, values))
    return mappings


def _curves(rig, mappings, count, gain):
    """Combine signed contributions before converting a control to its native rotation mode."""
    grouped = {}
    for entry in mappings:
        if len(entry.values) != count:
            raise ValueError(f"Timing and sample counts differ for {entry.channel}")
        group = grouped.setdefault((entry.bone, entry.path), {})
        delta = entry.scale * np.clip(entry.values * gain, 0., 1.)
        group[entry.index] = group.get(entry.index, 0.) + delta
    for (name, path), axes in grouped.items():
        if path.endswith(('.rotation_quaternion', '.rotation_axis_angle')):
            bone = rig.pose.bones[name]
            rest = bone.matrix_basis.to_quaternion()
            angles = np.zeros((count, 3))
            for index, values in axes.items():
                angles[:, index] = values
            samples = np.empty((count, 4))
            previous = rest
            for i, xyz in enumerate(angles):
                rot = rest @ Euler(xyz, 'XYZ').to_quaternion()
                rot.make_compatible(previous)
                previous = rot
                samples[i] = rot if bone.rotation_mode == 'QUATERNION' else (rot.angle, *rot.axis)
            for index, values in enumerate(samples.T):
                yield path, index, values
        else:
            base = rig.path_resolve(path)
            for index, values in axes.items():
                yield path, index, values + (base if isinstance(base, float) else base[index])


def apply(rig, mappings, times, fps, start, gain):
    """Bake only mapped channels on the chosen duplicate, leaving its original action intact."""
    if not rig or rig.type != 'ARMATURE' or any(m.owner == rig.as_pointer() for m in mappings):
        raise ValueError("Bake onto an armature copy")
    if not mappings:
        return 0
    frames = np.asarray(times, dtype=np.float64) * fps + start
    if (frames.ndim != 1 or not frames.size or not np.isfinite(frames).all()
            or not math.isfinite(gain) or np.any(np.diff(frames) <= 0)):
        raise ValueError("Invalid animation timing or gain")
    anim = rig.animation_data_create()
    original = anim.action
    old_slot = anim.action_slot
    action = original.copy() if original else bpy.data.actions.new("Zura | Rig controls")
    try:
        action.name = "Zura | " + rig.name
        if old_slot:
            slot = action.slots[list(original.slots).index(old_slot)]
        else:
            slot = action.slots.new(id_type='OBJECT', name=rig.name)
        layer = action.layers[0] if action.layers else action.layers.new("Facial controls")
        strip = layer.strips[0] if layer.strips else layer.strips.new(type='KEYFRAME')
        curves = strip.channelbag(slot, ensure=True).fcurves
        coords = np.empty((len(frames), 2), dtype=np.float32)
        coords[:, 0] = frames
        for path, index, values in _curves(rig, mappings, len(frames), gain):
            coords[:, 1] = values
            if not np.isfinite(coords).all():
                raise ValueError(f"Values outside the supported range for {path}")
            old = curves.find(path, index=index)
            if old:
                curves.remove(old)
            curve = curves.new(path, index=index)
            curve.keyframe_points.add(len(frames))
            curve.keyframe_points.foreach_set("co", coords.ravel())
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
            curve.update()
        anim.action = action
        anim.action_slot = slot
    except Exception:
        if anim.action == action:
            anim.action = original
            if old_slot:
                anim.action_slot = old_slot
        bpy.data.actions.remove(action)
        raise
    return len(mappings)
