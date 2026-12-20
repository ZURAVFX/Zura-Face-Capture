# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolve characters and sample named facial expressions at scene times."""
from functools import lru_cache
from pathlib import Path
import json
import math

import bpy
import numpy as np

from . import bridge, profiles

CHANNELS = tuple(sorted(set(profiles.MH.values())))
MAX_SAMPLES = 3600


def key_names(mesh):
    if mesh and mesh.type == 'MESH':
        keys = mesh.data.shape_keys
        if keys and keys.use_relative:
            return [k.name for k in keys.key_blocks[1:]]
    return []


def choose(context, options):
    src, dst = options.source, options.target
    if not src and not dst:
        selected = [o for o in context.selected_objects if o.type in {'MESH','ARMATURE','EMPTY'}]
        if len(selected) == 2 and context.active_object in selected:
            dst = context.active_object
            src = next(o for o in selected if o != dst)
    return src, dst or context.active_object


def mesh_for(obj, scene):
    """Pick the face, never prefer hair just because it has extra corrective keys."""
    if not obj or obj.type == 'MESH':
        return obj
    items = [o for o in obj.children_recursive if o.type == 'MESH' and o.name in scene.objects]
    if obj.type == 'ARMATURE':
        items.extend(o for o in scene.objects if o.type == 'MESH' and o.find_armature() == obj and o not in items)
    def score(m):
        keys = key_names(m)
        if not keys:
            return 0
        count = sum(bool(source_fields(name)) for name in keys)
        return (10000 if m.get('zura_take') else 0) + (1000 if 'cc_base_body' in m.name.lower() else 0) + count + 1
    candidates = [(score(m), m) for m in items]
    return max((p for p in candidates if p[0]), key=lambda p: (p[0], len(p[1].data.vertices)),
               default=(0,None))[1]


@lru_cache(maxsize=1)
def index():
    # Derive the inverse crosswalk from the forward routes, including averaged controls.
    identity = np.eye(len(CHANNELS))
    src = dict(zip(CHANNELS, identity))
    routes = bridge.arkit(src)
    routes.update(profiles.common(src, routes))
    inverse = {k: tuple(CHANNELS[i] for i in np.flatnonzero(v)) for k,v in routes.items()}
    for aliases in (profiles.CC, profiles.MH):
        inverse.update({k:(v,) for k,v in aliases.items()})
    return inverse


def source_fields(name):
    return index().get(profiles.canonical(name), ())


def controls(arm):
    """Find named float controls, including rigs using pose-bone custom properties."""
    if arm and arm.type == 'ARMATURE':
        for owner in [arm, *arm.pose.bones]:
            for name in owner.keys():
                if isinstance(owner[name], float) and source_fields(name):
                    yield owner, name


def rig_mapping(rig, values):
    entries = []
    for owner, prop in controls(rig):
        for field in source_fields(prop):
            if field in values:
                entries.append(dict(bone="" if owner == rig else owner.name, path="property", property=prop,
                                    channel=field, scale=1/len(source_fields(prop))))
    return {"bones":entries}


def _range(scene, owner):
    animation = owner.animation_data
    if animation and animation.action and not animation.nla_tracks and not animation.drivers:
        a,b = animation.action.frame_range
        return math.floor(a), math.ceil(b)
    return ((scene.frame_preview_start,scene.frame_preview_end) if scene.use_preview_range
            else (scene.frame_start,scene.frame_end))


def names_to_values(names, samples):
    values = {}
    # Share composite curves across their components only if a more precise source isn't available.
    for name, column in sorted(zip(names,samples.T), key=lambda pair: len(source_fields(pair[0]))):
        fields = source_fields(name)
        if fields:
            for field in fields:
                values.setdefault(field,column)
        else:
            values[name] = column
    return values


def sample(context, source, options):
    """Read a Zura take or evaluate the source independent of the destination rig."""
    scene = context.scene
    if not source:
        if not options.folder.strip():
            raise ValueError("Pick an animated source or choose a take folder")
        times, data = bridge.channels(Path(bpy.path.abspath(options.folder)) / "OpenXR.csv")
        return times, data, None
    obj = mesh_for(source,scene)
    if obj and obj.get("zura_take"):
        directory = Path(bpy.path.abspath(obj["zura_take"]))
        if not (directory / 'OpenXR.csv').is_file():
            raise ValueError("The source take has moved. Clear Source and choose its new take folder")
        times, data = bridge.channels(directory/'OpenXR.csv')
        return times, data, int(obj.get('zura_start',1))
    if obj and obj.get('zura_samples') and not obj.get('zura_profile'):
        raise ValueError("For an older Zura capture clear Source and choose its take folder")
    names = key_names(obj)
    props = []
    if not names and source.type == 'ARMATURE':
        props = list(controls(source))
        names = [name for _,name in props]
    if not names:
        raise ValueError("Source needs animated shape keys, named rig properties or a Zura capture")
    owner = source if props else obj.data.shape_keys
    first, last = _range(scene,owner)
    if scene.use_preview_range:
        first,last = scene.frame_preview_start,scene.frame_preview_end
    count = last-first+1
    if not 1 <= count <= MAX_SAMPLES or len(names)*count > 12000000:
        raise ValueError("Set a shorter preview range on the timeline (up to 3,600 frames)")
    if not props and not owner.animation_data:
        raise ValueError("The selected source has no shape key animation. Try swapping Source and Target")
    if not props and owner.animation_data and not (owner.animation_data.action or owner.animation_data.nla_tracks or owner.animation_data.drivers):
        raise ValueError("Source has no active action, drivers or NLA strips")
    samples = np.empty((count,len(names)),dtype=np.float32)
    frame, sub = scene.frame_current, scene.frame_subframe
    try:
        for i in range(count):
            scene.frame_set(first+i)
            if props:
                samples[i] = [o[n] for o,n in props]
            else:
                blocks = owner.key_blocks
                samples[i] = [k.value if not k.mute else 0.0 for k in blocks[1:]]
    finally:
        scene.frame_set(frame, subframe=sub)
    if not np.isfinite(samples).all():
        raise ValueError("The source has invalid expression values")
    if count > 1 and not np.any(np.ptp(samples,axis=0) > 1e-6):
        raise ValueError("No change in the source expressions. Check the animation or preview range")
    return np.arange(count)/bridge.scene_rate(scene), names_to_values(names,samples), first


def spec_from_file(path):
    if not path:
        return None
    doc = json.loads(Path(bpy.path.abspath(path)).read_text(encoding='utf-8-sig'))
    if not isinstance(doc,dict):
        raise ValueError("Expected a JSON key map or a bone map")
    return doc
