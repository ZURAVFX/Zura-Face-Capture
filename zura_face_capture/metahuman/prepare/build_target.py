# SPDX-License-Identifier: GPL-3.0-or-later
"""Convert private RigLogic samples to a relative shape-key mesh in background Blender."""
import json
import os
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def read_coords(block):
    xyz = np.empty((len(block.data), 3), np.float32)
    block.data.foreach_get('co', xyz.ravel())
    return xyz


def matrices(x):
    """Transform (position XYZ, quaternion XYZW, scale XYZ) into column-vector matrices."""
    w = x[..., 6]
    i, j, k = (x[..., q] for q in (3, 4, 5))
    result = np.zeros(x.shape[:-1] + (4, 4), np.float64)
    result[..., 0, :3] = np.stack([1-2*j*j-2*k*k, 2*(i*j-w*k), 2*(i*k+w*j)], -1)
    result[..., 1, :3] = np.stack([2*(i*j+w*k), 1-2*i*i-2*k*k, 2*(j*k-w*i)], -1)
    result[..., 2, :3] = np.stack([2*(i*k-w*j), 2*(j*k+w*i), 1-2*i*i-2*j*j], -1)
    result[..., :3, :3] *= x[..., None, 7:10]
    result[..., :3, 3] = x[..., :3]
    result[..., 3, 3] = 1.
    return result


def skinning(source, meta, controls):
    armature = source.find_armature()
    bones = {name: j for j, name in enumerate(meta['bones'])}
    if armature is None or not source.data.shape_keys:
        raise ValueError('The FBX needs a skinned MetaHuman face mesh and corrective morphs')
    # UE centimetres to Blender FBX local coordinates. Check placement before applying.
    flip = np.diag([1., -1., 1., 1.])
    xfs = flip @ matrices(controls) @ flip
    local = source.matrix_world.inverted() @ armature.matrix_world
    for name in ('head', 'FACIAL_L_LipCorner', 'FACIAL_C_Jaw', 'FACIAL_C_Nose'):
        ref = np.array(local @ armature.data.bones[name].head_local)
        error = np.linalg.norm(ref - xfs[0, bones[name], :3, 3])
        if error > 0.02:
            raise ValueError(f"Bind pose mismatch at {name}: {error:.4f} cm. Check your export pair.")
    deltas = (xfs @ np.linalg.inv(xfs[0]))[..., :3, :].astype(np.float32)
    groups = {v.index: bones[v.name] for v in source.vertex_groups if v.name in bones}
    links = np.asarray([(v.index, groups[g.group], g.weight)
                        for v in source.data.vertices for g in v.groups
                        if g.group in groups and g.weight > 0.])
    if not len(links):
        raise ValueError("No bone weights match the exported joint names")
    vi, bi = links[:, :2].astype(np.int64).T
    wt = links[:, 2].astype(np.float32)
    n = len(source.data.vertices)
    norm = np.bincount(vi, wt, minlength=n).astype(np.float32)
    if np.any(norm < .99):
        raise ValueError("Incomplete skin weights. Check your FBX and its armature.")
    wt /= norm[vi]

    def pose(index, xyz):
        p = deltas[index, bi]
        res = np.einsum('ijk,ik->ij', p[:, :, :3], xyz[vi]) + p[:, :, 3]
        return np.stack([np.bincount(vi, wt*c, minlength=n) for c in res.T], 1)
    return pose


def build(source, meta, controls):
    pose = skinning(source, meta, controls)
    rest = read_coords(source.data.shape_keys.key_blocks[0])
    weights = np.asarray(meta['weights'])
    if weights.shape != (len(controls), len(meta['morphs'])) or not np.isfinite(weights).all():
        raise ValueError("Invalid morph samples")
    target = source.copy()
    target.data = source.data.copy()
    target.name = 'MetaHuman | RigLogic poses'
    bpy.context.scene.collection.objects.link(target)
    target.modifiers.clear()
    target.parent = None
    target.matrix_world = Matrix.Identity(4)
    target.vertex_groups.clear()
    target.shape_key_clear()
    target.animation_data_clear()
    target.data.name = 'MetaHuman | LOD 0'
    target['source_mesh'] = meta['source']
    target['basis_method'] = 'Independent unit poses. Re-evaluate in Unreal for nonlinear effects.'
    amplitudes = {}
    basis = None
    for i, name in enumerate(meta['controls']):
        xyz = rest.copy()
        for j in np.flatnonzero(abs(weights[i]) > 1e-4):
            morph = meta['morphs'][j]
            block = source.data.shape_keys.key_blocks.get(morph)
            if block is None:
                raise KeyError(f'Missing FBX corrective {morph}')
            xyz += (read_coords(block) - rest) * weights[i, j]
        posed = pose(i, xyz) if i else xyz
        if not np.isfinite(posed).all():
            raise ValueError(f'Invalid sample for {name}')
        if i == 0:
            basis = posed
        amplitudes[name] = round(float(np.linalg.norm(posed - basis, axis=1).max() * 10), 4)
        co = np.ascontiguousarray(posed * .01, dtype=np.float32)
        block = target.shape_key_add(name=name, from_mix=False)
        block.data.foreach_set('co', co.ravel())
        if i == 0:
            target.data.vertices.foreach_set('co', co.ravel())
    for name in ['jawOpen', 'mouthCornerPullL', 'mouthCornerPullR', 'eyeBlinkL', 'eyeBlinkR']:
        if amplitudes.get('CTRL_expressions_' + name, 0.) < .1:
            raise ValueError(f'{name} has no meaningful movement. Check the face post-process rig.')
    target.data.update()
    return target, amplitudes


def prepare_view(target):
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    bpy.context.view_layer.update()
    for area in bpy.context.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        space = area.spaces.active
        space.region_3d.view_location = np.asarray(target.bound_box).mean(axis=0)
        space.region_3d.view_distance = max(target.dimensions) * 1.65
        space.region_3d.view_rotation = (.70710678, .70710678, 0., 0.)
        space.region_3d.view_perspective = 'ORTHO'
        space.overlay.show_overlays = False
        space.shading.color_type = 'MATERIAL'
        space.shading.show_object_outline = False
        space.clip_start = .001


def main():
    folder = os.environ.get('ZURA_MH_OUTPUT', '')
    if not bpy.app.background or bpy.data.filepath or not Path(folder).is_absolute():
        raise RuntimeError("Run in a fresh background Blender with ZURA_MH_OUTPUT set. See README.md.")
    root = Path(folder)
    destination = root / 'Zura MetaHuman.blend'
    report = root / 'motion_mm.json'
    if destination.exists() or report.exists():
        raise FileExistsError('Move any previous Zura MetaHuman.blend and motion_mm.json before rebuilding.')
    meta = json.loads((root / 'xforms.json').read_text(encoding='utf-8'))
    expected = json.loads(Path(__file__).with_name('controls.json').read_text(encoding='utf-8-sig'))
    if meta.get('format') != 'zura.riglogic.1' or meta.get('controls') != ['Basis'] + expected:
        raise ValueError('Re-export the face using the matching export_poses.py')
    controls = np.fromfile(root / 'xforms.f32', '<f4').reshape(len(expected) + 1, len(meta['bones']), 10)
    if not np.isfinite(controls).all():
        raise ValueError("Non-finite joint samples")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(root / 'source.fbx'), use_anim=False, ignore_leaf_bones=False)
    source = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
    target, report_data = build(source, meta, controls.astype(np.float64))
    for obj in list(bpy.data.objects):
        if obj != target:
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.orphans_purge(do_recursive=True)
    prepare_view(target)
    # Save in metres. Keep the original LOD0 UVs and materials for the artist.
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True):
        raise RuntimeError(f"Could not save {destination}")
    report.write_text(json.dumps(report_data, indent=2), encoding='utf-8')
    print("Saved", destination, len(expected), "unit poses")
    print("Near-static controls (under 0.01 mm):",
          [name for name in expected if report_data[name] < .01])


if __name__ == '__main__':
    main()
