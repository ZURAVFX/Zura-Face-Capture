# SPDX-License-Identifier: GPL-3.0-or-later
"""Zura Face Capture, Blender extension. Local single-camera animation."""
from pathlib import Path
import math
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from . import bridge, solve_panel


def _directory(options):
    if not options.folder.strip():
        raise ValueError("Choose a capture folder")
    return Path(bpy.path.abspath(options.folder))


def _placement(options, scene):
    return scene.frame_current if options.at_playhead else options.start


def _select(context, obj):
    for previous in context.selected_objects:
        previous.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    context.scene.frame_set(context.scene.frame_current)


def _target(_self, obj):
    return obj.type == "MESH" and obj.data.shape_keys and obj.data.shape_keys.use_relative


class ZURA_PG_capture(bpy.types.PropertyGroup):
    folder: StringProperty(name="Take folder", subtype="DIR_PATH", description="Folder containing geometry.npz or OpenXR.csv")
    at_playhead: BoolProperty(name="Start at playhead", default=True)
    start: IntProperty(name="First frame", default=1, min=-1048574, max=1048574)
    source_timing: BoolProperty(name="Set scene FPS and range", default=False,
        description="Set the global scene rate and playback range to this capture. Otherwise preserve the current scene timing")
    camera: BoolProperty(name="Add framing camera", default=True,
        description="Add the capture camera without replacing the active camera")
    target: PointerProperty(type=bpy.types.Object, name="Character", poll=_target)
    gain: FloatProperty(name="Intensity", min=0, max=3, default=1.0, subtype="FACTOR")
    custom: StringProperty(name="Key map", subtype="FILE_PATH",
        description="Optional JSON file mapping character shape keys to OpenXR channel names")
    offset: BoolProperty(name="Place copy alongside", default=True,
        description="Offset the animated duplicate along world X so the original remains visible")


class ZURA_OT_import_take(bpy.types.Operator):
    bl_idname = "zura.import_face_capture"
    bl_label = "Import animated head"
    bl_description = "Add a new mesh with animated shape keys to the current scene"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        scene = context.scene
        options = scene.zura_face_capture
        try:
            data = bridge.read_take(_directory(options))
            fps = float(data["fps"])
            start = _placement(options, scene)
            count = len(data["verts"])
            step = 1.0 if options.source_timing else bridge.scene_rate(scene) / fps
            if start + (count-1)*step > 1048574 or (options.source_timing and start < 0):
                raise ValueError("Choose a first frame within the scene playback range limits")
            obj = bridge.import_mesh(scene.collection, data, start, step)
            if options.camera:
                bridge.camera_for(scene.collection, data)
            if options.source_timing:
                bridge.set_rate(scene, fps)
                scene.frame_start = start
                scene.frame_end = start + count-1
            _select(context, obj)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Imported {count} samples at {fps:.3f} fps")
        return {"FINISHED"}


class ZURA_OT_retarget(bpy.types.Operator):
    bl_idname = "zura.retarget_face_capture"
    bl_label = "Animate character copy"
    bl_description = "Match OpenXR and ARKit key names on a separate mesh copy. Original animation stays intact"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        scene = context.scene
        options = scene.zura_face_capture
        try:
            times, values = bridge.channels(_directory(options) / "OpenXR.csv")
            target = options.target or context.active_object
            custom = bpy.path.abspath(options.custom) if options.custom else None
            pairs = bridge.mapping(target, values, custom)
            start, rate = _placement(options, scene), bridge.scene_rate(scene)
            if not math.isfinite(times[-1]*rate) or start + times[-1]*rate > 1048574:
                raise ValueError("Animation would exceed Blender's frame limit")
            obj = bridge.retarget(scene.collection, target, times, pairs, rate, start, options.gain)
            if options.offset:
                obj.matrix_world.translation.x += max(.01, target.dimensions.x * 1.15)
            _select(context, obj)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Animated {len(pairs)} of {len(obj.data.shape_keys.key_blocks)-1} shape keys on a copy")
        return {"FINISHED"}


class ZURA_PT_face_capture(bpy.types.Panel):
    bl_label = "Zura Face Capture"
    bl_idname = "ZURA_PT_face_capture"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Zura"

    def draw(self, context):
        layout = self.layout
        options = context.scene.zura_face_capture
        layout.use_property_split = False
        layout.use_property_decorate = False
        solve_panel.draw(layout,context)
        layout.label(text="Capture folder", icon="FILE_FOLDER")
        layout.prop(options, "folder", text="")
        if options.folder:
            solve_panel.button(layout,"FOLDER","Open take folder","FILE_FOLDER")
            solve_panel.button(layout,"EXPORT","Export BLEND, ABC and FBX","EXPORT")
        layout.prop(options, "at_playhead")
        if not options.at_playhead:
            layout.prop(options, "start")
        layout.separator()
        layout.label(text="Captured mesh", icon="MESH_DATA")
        layout.prop(options, "camera")
        layout.prop(options, "source_timing")
        layout.operator(ZURA_OT_import_take.bl_idname, icon="IMPORT")
        layout.separator()
        layout.label(text="Retarget expressions", icon="SHAPEKEY_DATA")
        layout.prop(options, "target")
        if not options.target:
            layout.label(text="Uses the active mesh")
        layout.prop(options, "custom")
        layout.prop(options, "gain", slider=True)
        layout.prop(options, "offset")
        layout.operator(ZURA_OT_retarget.bl_idname, icon="DUPLICATE")
        layout.separator()
        layout.operator("wm.url_open", text="ZURAVFX", icon="URL").url = "https://zuravfx.com/"


_CLASSES = (ZURA_PG_capture, ZURA_OT_import_take, ZURA_OT_retarget, ZURA_PT_face_capture)


def register():
    solve_panel.register()
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.zura_face_capture = PointerProperty(type=ZURA_PG_capture)


def unregister():
    solve_panel.unregister()
    del bpy.types.Scene.zura_face_capture
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
