# SPDX-License-Identifier: GPL-3.0-or-later
"""Export neutral and isolated expression poses from a MetaHuman in Unreal.

Run as a Python commandlet with rendering enabled. See README.md for setup.
The animation sequence is temporary. No game assets are saved.
"""
import json
import math
import os
from pathlib import Path
import struct
import uuid

import unreal as ue


def log(message):
    ue.log(f"Zura RigLogic | {message}")


def export_fbx(mesh, path):
    options = ue.FbxExportOption()
    for key, value in [('level_of_detail', False), ('export_morph_targets', True),
                       ('vertex_color', True), ('collision', False), ('export_source_mesh', True),
                       ('force_front_x_axis', False), ('ascii', False)]:
        options.set_editor_property(key, value)
    task = ue.AssetExportTask()
    task.object = mesh
    task.filename = str(path)
    task.automated = True
    task.prompt = False
    task.replace_identical = False
    task.exporter = ue.SkeletalMeshExporterFBX()
    task.options = options
    if not ue.Exporter.run_asset_export_task(task) or not path.is_file():
        raise RuntimeError(f"Could not export {path}: {task.errors}")


def unit_poses(skeleton, controls):
    missing = set(controls) - {str(k) for k in skeleton.get_curve_meta_data_names()}
    if missing:
        raise ValueError("Face skeleton is missing controls including " + ', '.join(sorted(missing)[:3]))
    tools = ue.AssetToolsHelpers.get_asset_tools()
    factory = ue.AnimSequenceFactory()
    factory.set_editor_property('target_skeleton', skeleton)
    seq = tools.create_asset('ZuraUnitPoses_' + uuid.uuid4().hex, '/Game/ZuraScratch',
                             ue.AnimSequence, factory)
    if not seq:
        raise RuntimeError("Could not initialise an in-memory animation sequence")
    rate = seq.data_model_interface.get_frame_rate()
    times = [f * rate.denominator / rate.numerator for f in range(len(controls) + 2)]
    controller = seq.controller
    controller.open_bracket('Zura unit poses', False)
    try:
        controller.set_number_of_frames(ue.FrameNumber(value=len(times) - 1), False)
        for j, name in enumerate(controls, 1):
            values = [float(i == j) for i in range(len(times))]
            ue.AnimationLibrary.add_curve(seq, name)
            ue.AnimationLibrary.add_float_curve_keys(seq, name, times, values)
    finally:
        controller.close_bracket(False)
    return seq, times


def components(transform):
    p, q, s = transform.translation, transform.rotation, transform.scale3d
    return (p.x, p.y, p.z, q.x, q.y, q.z, q.w, s.x, s.y, s.z)


def sample(mesh, controls, output):
    seq, times = unit_poses(mesh.get_editor_property('skeleton'), controls)
    editor = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    actor = editor.spawn_actor_from_class(ue.SkeletalMeshActor, ue.Vector(0, 0, 0), transient=True)
    try:
        component = actor.get_component_by_class(ue.SkeletalMeshComponent)
        component.set_skeletal_mesh_asset(mesh)
        component.set_editor_property('visibility_based_anim_tick_option',
                                      ue.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
        component.set_update_animation_in_editor(True)
        component.set_forced_lod(1)  # UE uses one-based forced LOD numbers.
        component.play_animation(seq, False)
        bones = [str(component.get_bone_name(i)) for i in range(component.get_num_bones())]
        morphs = [str(i) for i in mesh.get_all_morph_target_names()]
        if not morphs or 'FACIAL_C_Jaw' not in bones:
            raise RuntimeError("Expected a full-resolution assembled face with facial joints and morphs")
        meta = {'format': 'zura.riglogic.1', 'bones': bones, 'morphs': morphs,
                'controls': ['Basis'] + controls, 'weights': [], 'source': mesh.get_path_name()}
        row = struct.Struct(f"<{len(bones) * 10}f")
        with (output / 'xforms.f32').open('xb') as stream:
            for i, name in enumerate(meta['controls']):
                component.set_position(times[i], False)
                component.override_animation_data(seq, False, False, times[i], 1.)
                pp = component.get_post_process_instance()
                if pp is None:
                    raise RuntimeError("Enable the MetaHuman face post-process blueprint and RigLogic")
                if i and abs(component.get_anim_instance().get_curve_value(name) - 1.) > 1e-3:
                    raise RuntimeError(f"Control could not be evaluated at unit strength: {name}")
                pose = [f for bone in bones for f in components(component.get_socket_transform(bone))]
                weights = [pp.get_curve_value(m) for m in morphs]
                if not all(math.isfinite(x) for x in pose + weights):
                    raise ValueError(f"Non-finite evaluation at {name}")
                stream.write(row.pack(*pose))
                meta['weights'].append(weights)
                log(f"{i}/{len(controls)}  {name}")
        (output / 'xforms.json').write_text(json.dumps(meta), encoding='utf-8')
    finally:
        editor.destroy_actor(actor)


def main():
    cmd = ue.SystemLibrary.get_command_line().lower()
    if '-run=pythonscript' not in cmd or '-allowcommandletrendering' not in cmd or '-nullrhi' in cmd:
        raise RuntimeError('Run using -run=pythonscript -AllowCommandletRendering without -nullrhi')
    asset = os.environ.get('ZURA_MH_MESH', '').strip()
    folder = os.environ.get('ZURA_MH_OUTPUT', '').strip()
    if not asset.startswith('/Game/') or not folder or not Path(folder).is_absolute():
        raise ValueError("Set ZURA_MH_MESH and ZURA_MH_OUTPUT first. See README.md.")
    controls = json.loads(Path(__file__).with_name('controls.json').read_text(encoding='utf-8-sig'))
    mesh = ue.load_asset(asset)
    if not isinstance(mesh, ue.SkeletalMesh) or not mesh.get_editor_property('post_process_anim_blueprint'):
        raise ValueError('Choose an assembled MetaHuman face skeletal mesh with a post-process blueprint')
    output = Path(folder)
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError("Choose a new or empty ZURA_MH_OUTPUT folder")
    export_fbx(mesh, output / 'source.fbx')
    sample(mesh, controls, output)
    log(f"Export complete: {output}")


if __name__ == '__main__':
    main()
