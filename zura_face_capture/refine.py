# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-performance adjustments. Never modify a source or an imported take."""
import math

import bpy
import numpy as np


def smooth_brows(samples, seconds, strength):
    # Symmetric time-domain filter. Preserve constants, endpoints and shot timing.
    if not strength or len(samples) < 3:
        return samples
    sigma = .060 * strength / float(np.median(np.diff(seconds)))
    if sigma < .10:
        return samples
    radius = min(len(samples)-1, 64, math.ceil(3*sigma))
    k = np.exp(-.5*(np.arange(-radius, radius+1)/sigma)**2)
    return np.convolve(np.pad(samples, radius, mode="edge"), k/k.sum(), mode="valid")


def adjusted(source, times, options, from_take=False):
    result = {}
    # GNM eye weights are estimates. Calibrate each eyelid only when a take
    # contains a clear excursion. Never normalise flat noise into an invented blink.
    calibrate = from_take and options.adapt_eyes and len(times) > 10
    for name, samples in source.items():
        if name.startswith(('brow_lowerer_', 'inner_brow_raiser_', 'outer_brow_raiser_')):
            samples = smooth_brows(samples, times, options.brow_smoothing)
        if calibrate and name.startswith('eyes_closed_'):
            low, high = np.percentile(samples, [20,99.5])
            if .16 < high-low < .84:
                samples = np.clip((samples-low)*min(3.2, .93/(high-low)),0,1)
        if calibrate and name.startswith('eyes_look_'):
            samples = np.maximum(samples-np.median(samples),0.) * .46
        scale = (options.gaze if name.startswith('eyes_look_') else
                 options.blink if name.startswith('eyes_closed_') else
                 options.jaw if name == 'jaw_drop' else 1.0)
        result[name] = samples * scale if scale != 1 else samples
    return result


def tag(result, selection, source, options):
    result["zura_original"] = selection
    if source:
        result["zura_driver"] = source
    else:
        result["zura_folder"] = bpy.path.abspath(options.folder)
    result["zura_config"] = str((options.profile, options.joints, options.parts, options.custom, options.head_bone))


def compatible(result, selection, source, options):
    return bool(result and selection and result.get("zura_original") == selection
                and result.get("zura_driver") == source and
                (source or result.get("zura_folder") == bpy.path.abspath(options.folder))
                and result.get("zura_config") == str((options.profile, options.joints, options.parts, options.custom, options.head_bone))
                and (not options.head_motion or result.get("zura_head_control")))


def _targets(result):
    # Only the specific duplicate set created by this extension may be refreshed.
    members = [result]
    if result.get("zura_group"):
        members = [o for o in result.users_collection[0].objects
                   if o.get("zura_group") == result["zura_group"]]
    targets = {}
    for obj in members:
        if obj.type == 'ARMATURE' and obj.get('zura_joint_action'):
            owner = obj
        elif obj.type == 'MESH' and obj.get('zura_channels') and obj.data.shape_keys:
            owner = obj.data.shape_keys
        else:
            continue
        if not owner.animation_data or not owner.animation_data.action:
            raise ValueError("Missing animation. Use Retarget for a fresh copy")
        key = obj.get("zura_member", "single")
        if key in targets:
            raise ValueError("The result contains duplicated parts. Use Retarget for a fresh copy")
        targets[key] = owner.animation_data
    return targets


def swap_actions(existing, staged):
    """Apply a validated replacement transaction. Blender undo retains the previous actions."""
    old, new = _targets(existing), _targets(staged)
    if not old or old.keys() != new.keys():
        raise ValueError("Character parts changed. Use Retarget for a fresh copy")
    backup = [(ad, ad.action, ad.action_slot) for ad in old.values()]
    try:
        for k, ad in old.items():
            ad.action = new[k].action
            if new[k].action_slot:
                ad.action_slot = new[k].action_slot
        for name in ('zura_channels','zura_samples','zura_start','zura_end'):
            existing[name] = staged[name]
        controller = existing.get("zura_head_control")
        replacement = staged.get("zura_head_control")
        if controller:
            track = controller.animation_data_create()
            if replacement:
                track.action = replacement.animation_data.action
                track.action_slot = replacement.animation_data.action_slot
            else:
                track.action = None
                controller.rotation_quaternion = (1,0,0,0)
    except Exception:
        for ad, action, slot in backup:
            ad.action = action
            if slot:
                ad.action_slot = slot
        raise


def discard(staged):
    group = staged.users_collection[0] if staged.get('zura_group') else None
    for obj in list(group.objects) if group else [staged]:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data and not data.users:
            if isinstance(data,bpy.types.Armature):
                bpy.data.armatures.remove(data)
            elif isinstance(data,bpy.types.Mesh):
                bpy.data.meshes.remove(data)
    if group:
        bpy.data.collections.remove(group)
