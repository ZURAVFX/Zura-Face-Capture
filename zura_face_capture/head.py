# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in relative head rotation on a copied rig or a prepared standalone MetaHuman."""
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

BASIS = Matrix(((1,0,0), (0,0,1), (0,-1,0))).to_quaternion()
NAMES = ("CC_Base_Head","mixamorig:Head","mixamorig_Head","head","Head","head.x","CTRL_head","CTRL-head")


def _q(vector):
    v = Vector(vector)
    return Quaternion(v.normalized(), v.length) if v.length > 1e-10 else Quaternion()


def read(folder, times):
    if not folder or not (Path(folder)/"motion.npz").is_file():
        raise ValueError("Head motion needs a Zura take with motion.npz")
    with np.load(Path(folder)/"motion.npz",allow_pickle=False) as motion:
        rotations = motion["rotations"]
        rate = float(motion["fps"])
        if (rotations.shape != (len(times),4,3) or not np.isfinite(rotations).all()
                or not 1<=rate<=120 or not np.allclose(np.arange(len(times))/rate,times,atol=2e-6,rtol=0)):
            raise ValueError("Head motion timing does not match the take")
    poses = [_q(frame[0]) @ _q(frame[1]) for frame in rotations]
    neutral = poses[0].inverted()
    result = [BASIS @ (p @ neutral) @ BASIS.inverted() for p in poses]
    for i in range(1,len(result)):
        result[i].make_compatible(result[i-1])
    return result


def joint(arm, requested=""):
    if arm is None:
        return None
    for name in ((requested,) if requested else NAMES):
        if name in arm.pose.bones:
            return arm.pose.bones[name]
    return None


def validate(target, profile, name):
    rig = target if target.type == 'ARMATURE' else target.find_armature()
    if rig and joint(rig,name):
        return
    if not rig and profile == "MH" and target.get("basis_method"):
        return
    raise ValueError("Choose the head bone in Advanced or turn off Head motion. A loose body mesh needs a rig")


def _hook(avatar, controller):
    """Pin the shoulders while moving the skull on a prepared RigLogic mesh."""
    keys = avatar.data.shape_keys.key_blocks
    base = keys[0]
    def centre(key):
        shape = keys.get('CTRL_expressions_'+key)
        if not shape:
            raise ValueError("Missing MetaHuman head anchors")
        xyz=np.empty((len(base.data),3),dtype='f')
        posed=np.empty_like(xyz)
        base.data.foreach_get('co',xyz.ravel())
        shape.data.foreach_get('co',posed.ravel())
        distance = np.linalg.norm(xyz-posed,axis=1)
        return Vector(np.median(xyz[distance>.75*distance.max()],axis=0))
    left,right=centre("eyeBlinkL"),centre("eyeBlinkR")
    scale=(left-right).length
    if not scale>.00001:
        raise ValueError("Unable to locate the eyes on this target")
    eyes=(left+right)*.5
    pivot=eyes+Vector((0,1.02*scale,-.78*scale))
    controller.location=avatar.matrix_world @ pivot
    group=avatar.vertex_groups.new(name="Zura | Head")
    # Rigid skull, smooth blend down the back of the neck, fixed shoulders.
    buckets={}
    for vertex in avatar.data.vertices:
        v=(vertex.co-eyes)/scale
        lower = -1.96 + .79*min(1.,max(0.,(v.y+.12)/1.12))
        a=min(1.,max(0.,1+(v.z-lower)/.93))
        weight=round(255*a*a*(3-2*a))
        if weight:
            buckets.setdefault(weight,[]).append(vertex.index)
    for weight,ids in buckets.items():
        group.add(ids,weight/255,'REPLACE')
    hook=avatar.modifiers.new("Zura | Head rotation",'HOOK')
    hook.object=controller
    hook.vertex_group=group.name
    hook.falloff_type='NONE'
    hook.matrix_inverse = Matrix.Translation(-controller.location) @ avatar.matrix_world
    return hook


def attach(result, data, name, frames, collection):
    """Keep head motion on an independent helper so artists can mute it at any time."""
    rig=result if result.type=='ARMATURE' else result.find_armature()
    controller=bpy.data.objects.new("Zura | Head motion",None)
    collection.objects.link(controller)
    controller.empty_display_type='PLAIN_AXES'
    controller.empty_display_size=.035
    controller.rotation_mode='QUATERNION'
    controller.hide_render=True
    basis=Quaternion()
    if rig:
        bone=joint(rig,name)
        if not bone:
            raise ValueError("Missing head bone on copied rig")
        basis=(rig.matrix_world @ bone.bone.matrix_local).to_quaternion()
        constraint=bone.constraints.new('COPY_ROTATION')
        constraint.name="Zura | Head rotation"
        constraint.target=controller
        # Unparented helpers need WORLD here. Their quaternion is already
        # expressed in the head bone basis. LOCAL can evaluate to identity.
        constraint.target_space='WORLD'
        constraint.owner_space='LOCAL'
        constraint.mix_mode='BEFORE'
    else:
        _hook(result,controller)
        for part in collection.objects:
            if (part.type=='MESH' and part!=result and part.parent in (None,result)
                    and not any(m.type=='SURFACE_DEFORM' and m.target==result for m in part.modifiers)):
                world = part.matrix_world.copy()
                part.parent=controller
                part.matrix_parent_inverse=Matrix.Translation(-controller.location)
                part.matrix_basis=world
    for t,q in zip(frames,data):
        controller.rotation_quaternion=basis.inverted() @ q @ basis
        controller.keyframe_insert("rotation_quaternion",frame=float(t))
    controller.animation_data.action.name="Zura | Head rotation"
    controller.hide_set(True)
    result['zura_head_control']=controller
    result['zura_head_bone']=bone.name if rig else ''
