# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure a target's lip response in its own bind space. No hardcoded target vertex IDs."""
from pathlib import Path
import numpy as np
from . import transfer


def reference(directory, times):
    """Each row is the exposure time, vertical lip gap and mouth width, normalised by eye span."""
    file = Path(directory) / 'speech.csv'
    if not file.is_file() or not 30 < file.stat().st_size <= 1024*1024:
        return None
    try:
        table = np.loadtxt(file, delimiter=',', skiprows=1, ndmin=2)
    except (OSError, ValueError):
        return None
    if (table.shape != (len(times),3) or not np.all(np.isfinite(table))
            or not np.allclose(times, table[:,0], atol=.0001, rtol=0)
            or np.any((table[:,1]<0)|(table[:,1]>.60))
            or np.any((table[:,2]<.14)|(table[:,2]>1.25))):
        return None
    return table[:,1:]


def _coords(block):
    v = np.empty(3*len(block.data),dtype=np.float32)
    block.data.foreach_get('co',v)
    return v.reshape(-1,3).astype(float)


def _centre(basis, movement):
    amount = np.linalg.norm(movement,axis=1)
    if amount.max() < 1e-7:
        raise ValueError("Empty anchor")
    return np.median(basis[amount >= .72*amount.max()], axis=0)


def _unit(axis):
    n = np.linalg.norm(axis)
    if n < 1e-7:
        raise ValueError("Ambiguous facial axes")
    return axis/n


def _measure(obj, pairs, driven_jaw):
    keys = obj.data.shape_keys.key_blocks
    lookup = {}
    for name in pairs:
        fields = transfer.source_fields(name)
        if len(fields)==1:
            lookup.setdefault(fields[0],name)
    rest = _coords(keys[0])
    def delta(field):
        return _coords(keys[lookup[field]]) - rest

    pupils = [_centre(rest,delta('eyes_closed_'+s)) for s in 'lr']
    corners = [_centre(rest,delta('lip_corner_puller_'+s)) for s in 'lr']
    origin = np.mean(corners,axis=0)
    side = _unit(pupils[0]-pupils[1])
    up = np.mean(pupils,axis=0) - origin
    up = _unit(up-side*(up@side))
    front = np.cross(up,side)
    if (origin - np.mean(rest,axis=0))@front < 0:
        front = -front
    # Inner eyelid centres sit slightly inside the outer eye corners.
    scale = np.linalg.norm(pupils[0]-pupils[1])*1.38
    xyz = (rest-origin) @ np.stack([side,up,front],axis=1)/scale
    jaw = delta('jaw_drop')
    if driven_jaw:
        rig = obj.find_armature()
        group = obj.vertex_groups.get('CC_Base_JawRoot')
        if not rig or not group or 'CC_Base_JawRoot' not in rig.data.bones:
            return None
        pivot = obj.matrix_world.inverted() @ rig.matrix_world @ rig.data.bones['CC_Base_JawRoot'].head_local
        weight = np.array([sum(g.weight for g in v.groups if g.group==group.index) for v in obj.data.vertices])
        # First-order change at small openings of the live jaw joint.
        jaw += np.cross(side, rest-np.array(pivot))*weight[:,None]*np.deg2rad(27)
    movement = -(jaw@up)/scale
    # Choose neighbouring vertices across the closed lip seam. Exclude teeth,
    # tongue and depth-separated pairs using the mouth deformation itself.
    small = (abs(xyz[:,0]) < .036) & (abs(xyz[:,1]) < .106)
    if small.sum()<5:
        return None
    small &= xyz[:,2] > xyz[small,2].max()-.146
    upper = np.flatnonzero(small & (movement<.065))
    lower = np.flatnonzero(small & (movement>.112))
    if not (0 < len(upper)<512 and 0 < len(lower)<512):
        return None
    delta_xyz = xyz[upper,None]-xyz[lower]
    dist = np.linalg.norm(delta_xyz,axis=2)
    cost = dist + .09*np.abs(xyz[upper,0,None]) - .022*xyz[upper,2,None]
    a,b=np.unravel_index(cost.argmin(),cost.shape)
    hi,lo=upper[a],lower[b]
    jaw_response = movement[lo]-movement[hi]
    if dist[a,b]>.048 or not .115 < jaw_response < .72:
        return None
    response = {}
    for name in pairs:
        block = keys[name]
        if block.relative_key != keys[0] or block.vertex_group:
            return None
        delta_ab = np.array(block.data[hi].co)-np.array(block.data[lo].co)
        response[name] = ((delta_ab-(rest[hi]-rest[lo]))@up)/scale
    response[lookup['jaw_drop']] = jaw_response
    return response,lookup['jaw_drop'],float(max(0.,xyz[hi,1]-xyz[lo,1]))


def fit(obj, values, pairs, measured, gain, jaw_gain, driven_jaw, profile):
    """Correct closure and articulation using this mesh's actual response, or keep the direct map."""
    if measured is None or not gain or not jaw_gain or 'jaw_drop' not in values:
        return values, None
    try:
        result = _measure(obj,pairs,driven_jaw)
    except (KeyError, ValueError, ArithmeticError):
        return values, None
    if result is None:
        return values, None
    response,key,neutral = result
    # Large non-linear poses can have exaggerated creases as additive shapes.
    # Keep speech timing separate from brow filtering.
    width = measured[:,1]
    gap = measured[:,0]
    press = np.clip(1.0-gap/.035,0,1)
    adjusted = values.copy()
    for name,v in values.items():
        if name.startswith("lip_funneler_"):
            adjusted[name] = v*(1-.82*press)
        elif name.startswith("lower_lip_depressor_"):
            adjusted[name] = v*(1-.60*press)
        elif profile=="MH" and name.startswith("dimpler_"):
            adjusted[name] = v*.60
        elif profile=="MH" and name.startswith("lip_stretcher_"):
            adjusted[name] = np.clip(v+.30*np.maximum(0,width-.6),0,1)
    from . import bridge
    mapped = bridge.mapping(obj,adjusted,profile=profile)
    predicted = neutral + sum(response[name]*mapped[name] for name in response if name!=key)
    # Solve at unit strength. User gain is a final artistic adjustment.
    raw = values['jaw_drop']/jaw_gain
    # The closest mesh seam is inside the lips. A small projected opening can
    # still be closed at the seam, especially for the stacked MetaHuman poses.
    contact = (.021 if profile == "MH" else .011) * np.clip(1-gap/.20, 0, 1)
    desired = np.clip((gap-contact-predicted)/response[key],0,1)
    change = np.clip(desired-raw,-.16,.16)
    if len(change)>2:
        change = np.convolve(np.pad(change,1,mode="edge"), [.16,.68,.16], mode='valid')
    corrected = np.clip(raw+.82*change,0,1) * (1-.83*press)
    adjusted['jaw_drop'] = corrected*jaw_gain
    return adjusted, float(response[key])
