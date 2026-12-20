# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Duplicate a single exported CC character, including attached meshes and native face joints."""
import math
import uuid

import bpy
from mathutils import Quaternion, Vector

from . import bridge, bone_map
from .profiles import token


def cc_rig(mesh):
    rig = mesh.find_armature()
    if rig and any(b.name.startswith("CC_Base_") for b in rig.data.bones):
        return rig
    return None


def check_bind(target, rig):
    """Catch a gross mesh / skeleton axis mismatch before rotating the jaw."""
    jaw = rig.data.bones.get("CC_Base_JawRoot")
    group = target.vertex_groups.get("CC_Base_JawRoot")
    if not jaw or not group:
        return
    # Rest coordinates, independent of the current facial pose.
    jaw_points = [v.co for v in target.data.vertices
                  if any(g.group == group.index and g.weight > .5 for g in v.groups)]
    if len(jaw_points) < 4:
        return
    centre = target.matrix_world @ (sum(jaw_points, Vector()) / len(jaw_points))
    pivot = rig.matrix_world @ jaw.head_local
    if (centre - pivot).length > .35 * max(target.dimensions):
        raise ValueError("CC jaw is far outside the weighted face. Check the FBX/GLB bind axes, "
                         "or disable Animate CC jaw and eyes for shape keys only")


def _members(scene, rig):
    # Never include a second rig, cameras, scene props or lights.
    group = {rig}
    for obj in scene.objects:
        if obj.type == "MESH" and obj.find_armature() == rig:
            group.add(obj)
            parent = obj.parent
            while parent and parent.type == "EMPTY":
                group.add(parent)
                parent = parent.parent
    for obj in rig.children_recursive:
        if obj.name in scene.objects and obj.type in {"MESH", "EMPTY"} and obj.find_armature() in (None, rig):
            if not any(p.type == "ARMATURE" and p != rig for p in _parents(obj)):
                group.add(obj)
    return group


def _parents(obj):
    while obj.parent:
        obj = obj.parent
        yield obj


def _remap(obj, copies):
    if obj.parent in copies:
        # Assigning parent resets Blender's inverse, which moves FBX hair and accessories.
        inverse = obj.matrix_parent_inverse.copy()
        parent_type, parent_bone = obj.parent_type, obj.parent_bone
        obj.parent = copies[obj.parent]
        obj.parent_type = parent_type
        if parent_type == 'BONE':
            obj.parent_bone = parent_bone
        obj.matrix_parent_inverse = inverse
    for mod in obj.modifiers:
        if getattr(mod, "object", None) in copies:
            mod.object = copies[mod.object]
        if getattr(mod, "target", None) in copies:
            mod.target = copies[mod.target]
    for con in obj.constraints:
        if getattr(con, "target", None) in copies:
            con.target = copies[con.target]
    _drivers(obj, copies)


def _drivers(owner, copies):
    if owner.animation_data:
        for driver in owner.animation_data.drivers:
            for var in driver.driver.variables:
                for target in var.targets:
                    if target.id in copies:
                        target.id = copies[target.id]


def _animate_joints(rig, source, times, fps, start, gain, names):
    # Standard Reallusion FBX anatomy. Jaw_Open alone is a skin corrective.
    # Evaluate head-space axes from each rest bone so FBX axis conversion is safe.
    orient = rig.matrix_world.to_quaternion().inverted()
    right = orient @ Vector((1, 0, 0))
    up = orient @ Vector((0, 0, 1))
    rest_bones = rig.data.bones
    left_eye, right_eye = (rest_bones.get("CC_Base_"+side+"_Eye") for side in 'LR')
    head, neck = rest_bones.get("CC_Base_Head"), rest_bones.get("CC_Base_NeckTwist01")
    if left_eye and right_eye:
        axis = left_eye.head_local - right_eye.head_local
        if axis.length > 1e-6:
            right = axis.normalized()
    if neck and head:
        axis = head.head_local - neck.head_local
        axis -= right * axis.dot(right)
        if axis.length > 1e-6:
            up = axis.normalized()
    anim = rig.animation_data
    if anim and anim.action:
        # Preserve the body slot in multi-slot actions.
        slot_index = list(anim.action.slots).index(anim.action_slot) if anim.action_slot else None
        anim.action = anim.action.copy()
        if slot_index is not None:
            anim.action_slot = anim.action.slots[slot_index]
    count = 0
    for name in ("CC_Base_JawRoot", "CC_Base_L_Eye", "CC_Base_R_Eye"):
        p = rig.pose.bones.get(name)
        if not p:
            continue
        # Do not double-drive an Auto Setup or constrained rig.
        if any(not c.mute and c.influence for c in p.constraints) or (
                anim and any(d.data_path.startswith(p.path_from_id()+".rotation") and not d.mute for d in anim.drivers)):
            continue
        inverse = p.bone.matrix_local.to_quaternion().inverted()
        x, z = inverse @ right, inverse @ up
        rest = p.matrix_basis.to_quaternion()
        side = "l" if "_L_" in name else "r"
        jaw = name.endswith("JawRoot")
        if jaw and ("jaw_drop" not in source or not names.intersection({"jawopen","a25jawopen","turnjawdown"})):
            continue
        if not jaw and not any(f"eyes_look_{d}_{side}" in source for d in ("up","down","left","right")):
            continue
        p.rotation_mode = "QUATERNION"
        for i, t in enumerate(times):
            def sample(key):
                return min(1., max(0., float(source[key][i]) * gain)) if key in source else 0.
            if jaw:
                rot = Quaternion(x, math.radians(27) * sample("jaw_drop"))
            else:
                pitch = sample("eyes_look_down_"+side) - sample("eyes_look_up_"+side)
                yaw = sample("eyes_look_left_"+side) - sample("eyes_look_right_"+side)
                rot = Quaternion(z, math.radians(30) * yaw) @ Quaternion(x, math.radians(20) * pitch)
            p.rotation_quaternion = rot @ rest
            p.keyframe_insert("rotation_quaternion", frame=start+float(t)*fps, group=name)
        count += 1
    if count:
        rig.animation_data.action.name = "Zura | CC facial joints"
    return count


def duplicate_character(scene, target, source, times, pairs, fps, start, gain, offset, joints, profile,
                        controls=None):
    rig = target if target.type == 'ARMATURE' else target.find_armature()
    if rig:
        group = _members(scene, rig)
    elif target.parent and target.parent.type == "EMPTY":
        # A mesh group, such as a head with detached eyes and teeth.
        group = {o for o in target.parent.children if o.type == "MESH" and not o.find_armature()
                 and o.name in scene.objects and not o.get('zura_group')}
    else:
        group = {target}
    group.add(target)
    # A detached brow or lash strip often follows the face through Surface Deform.
    if target.type == 'MESH':
        group.update(o for o in scene.objects if o.type == 'MESH' and
                     (o.parent == target or any(m.type == 'SURFACE_DEFORM' and m.target == target
                                                 for m in o.modifiers)))
    use_joints = not controls and joints and profile == "CC" and cc_rig(target) is not None
    if use_joints:
        check_bind(target, rig)
    # Preflight before allocating Blender data. A custom override applies only to the chosen mesh.
    lookup = {} if controls else {target: pairs}
    for ob in group if not controls else ():
        if ob.type == "MESH" and ob != target and ob.data.shape_keys and ob.data.shape_keys.use_relative:
            other = bridge.mapping(ob, source, profile=profile, allow_empty=True)
            if other:
                lookup[ob] = other
    collection = bpy.data.collections.new("Zura | "+target.name)
    scene.collection.children.link(collection)
    copies = {}
    batch = uuid.uuid4().hex
    try:
        for old in group:
            clone = old.copy()
            copies[old] = clone
            clone.name = old.name + " | Zura"
            clone["zura_group"] = batch
            clone["zura_member"] = old.name
            for prop in ("zura_joint_action", "zura_channels", "zura_driver", "zura_folder",
                         "zura_head_control", "zura_head_bone"):
                if prop in clone:
                    del clone[prop]
            if old in lookup or old is rig or (controls and old.type == "MESH" and old.data.shape_keys):
                clone.data = old.data.copy()
            collection.objects.link(clone)
            if old.name in bpy.context.view_layer.objects:
                clone.hide_set(old != target and old.hide_get())
            if old == target:
                clone.hide_viewport = clone.hide_render = clone.hide_select = False
        for clone in copies.values():
            _remap(clone, copies)
            if controls and clone.type == 'MESH' and clone.data.shape_keys:
                _drivers(clone.data.shape_keys, copies)
        arm = copies.get(rig)
        for bone in arm.pose.bones if arm else ():
            for con in bone.constraints:
                if getattr(con, "target", None) in copies:
                    con.target = copies[con.target]
        for old, mapped in lookup.items():
            bridge.animate_keys(copies[old], times, mapped, fps, start, gain)
        if offset:
            delta = Vector((max(.01, target.dimensions.x*1.15), 0, 0))
            for original, obj in copies.items():
                if original.parent not in copies:
                    world = original.matrix_world.copy()
                    world.translation += delta
                    obj.matrix_world = world
        bpy.context.view_layer.update()
        body = copies[target]
        body["zura_animated_meshes"] = len(lookup)
        if controls:
            body["zura_channels"] = bone_map.apply(arm, controls, times, fps, start, gain)
            body["zura_animated_joints"] = len({control.bone for control in controls if control.bone})
            body["zura_start"] = start
            body["zura_end"] = float(start + times[-1]*fps)
        else:
            body["zura_animated_joints"] = _animate_joints(
                arm, source, times, fps, start, gain, {token(k) for k in pairs}) if use_joints else 0
        if controls or body["zura_animated_joints"]:
            arm["zura_joint_action"] = True
        return body
    except Exception:
        for old, obj in copies.items():
            data = obj.data if obj.data != old.data else None
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and not data.users:
                (bpy.data.armatures if old is rig else bpy.data.meshes).remove(data)
        bpy.data.collections.remove(collection)
        raise
