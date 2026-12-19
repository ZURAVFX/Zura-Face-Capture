# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Batch export in a fresh Blender background process, independent of the user's file."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import bpy

if __package__:
    from . import bridge
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import bridge


def configure(scene, data):
    scene.frame_start = 1
    scene.frame_end = len(data["verts"])
    bridge.set_rate(scene, float(data["fps"]))
    scene.render.resolution_x, scene.render.resolution_y = map(int, data["size"])
    scene.render.resolution_percentage = 100
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.film_transparent = True
    scene.render.filepath = "//frames/Capture_"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.display.render_aa = "8"
    scene.display.matcap_ssao_distance = .009
    scene.display.matcap_ssao_samples = 24
    scene.camera = bridge.camera_for(scene.collection, data)
    def light(shading):
        shading.light = "STUDIO"
        shading.studio_light = "studio.sl"
        shading.color_type = "MATERIAL"
        shading.show_object_outline = False
        shading.show_cavity = True
        shading.cavity_type = "BOTH"
        shading.cavity_ridge_factor = .55
        shading.cavity_valley_factor = 1.5
        shading.curvature_ridge_factor = .4
        shading.curvature_valley_factor = .65
    light(scene.display.shading)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.clip_start = .001
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = "CAMERA"
            space.region_3d.view_location = (0.0, float(data["verts"][:, :, 1].mean()), 0.0)
            space.region_3d.view_distance = .55
            bridge.fit_camera(area, data)
            if space.shading.type == "SOLID":
                light(space.shading)


def main():
    if not bpy.app.background:
        raise RuntimeError("Run this script in a fresh Blender background process")
    parser = argparse.ArgumentParser()
    parser.add_argument("take", type=Path)
    parser.add_argument("--formats", nargs="+", choices=("abc", "fbx", "blend"), default=("blend", "abc", "fbx"))
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    data = bridge.read_take(args.take)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure(scene, data)
    obj = bridge.import_mesh(scene.collection, data)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    scene.frame_set(1)
    out = args.take.resolve() / "Blender"
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=out) as staging:
        files = {fmt: Path(staging) / ("Capture." + fmt) for fmt in args.formats}
        for fmt, path in files.items():
            print(f"Zura Face Capture | Writing {path.name}", flush=True)
            if fmt == "blend":
                status = bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, copy=True)
            elif fmt == "abc":
                status = bpy.ops.wm.alembic_export(
                    filepath=str(path), selected=True, as_background_job=False, face_sets=True,
                    start=1, end=scene.frame_end, init_scene_frame_range=False)
            else:
                status = bpy.ops.export_scene.fbx(
                    filepath=str(path), use_selection=True, object_types={"MESH"},
                    use_mesh_modifiers=False, bake_anim=True, bake_anim_use_all_actions=False,
                    bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.0)
            if "FINISHED" not in status or not path.is_file() or path.stat().st_size == 0:
                raise RuntimeError(f"Failed to export {path.name}")
        for path in files.values():
            path.replace(out / path.name)
    print(f"Zura Face Capture | Saved {len(files)} files to {out}", flush=True)


if __name__ == "__main__":
    main()
