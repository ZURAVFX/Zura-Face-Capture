# SPDX-License-Identifier: GPL-3.0-or-later
"""Zura Face Capture, Blender extension. Local single-camera animation."""
from pathlib import Path
import math
import bpy
import bpy.utils.previews
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty, EnumProperty
from . import bridge, solve_panel, character, profiles, transfer, bone_map, refine, articulation, head

_ICONS = None
_SITE = "https://zuravfx.com/products/zura-face-capture/"
_RELEASE = "https://github.com/ZURAVFX/Zura-Face-Capture/releases"
_VERSION = "1.1.2"


def _profile(obj, requested):
    if requested != 'AUTO':
        return requested
    return profiles.detect([k.name for k in obj.data.shape_keys.key_blocks[1:]])


def _web(row, label, url, icon='URL'):
    row.operator("wm.url_open", text=label, icon=icon).url = url


def _brand(layout):
    strip = layout.split(factor=.69, align=True)
    header = strip.row(align=True)
    header.alignment = 'LEFT'
    if _ICONS and "zura" in _ICONS:
        header.template_icon(icon_value=_ICONS["zura"].icon_id, scale=1.55)
    header.label(text="ZURAVFX   /   " + _VERSION, translate=False)
    _web(strip, "Tools", "https://zuravfx.com/products/", "TOOL_SETTINGS")
    row = layout.row(align=True)
    _web(row, "Instagram", "https://www.instagram.com/emvfx/", "CAMERA_DATA")
    _web(row, "YouTube", "https://www.youtube.com/@zurasaur", "PLAY")
    layout.separator()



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
    context.scene.frame_set(context.scene.frame_current, subframe=context.scene.frame_subframe)


def _selectable(_self, obj):
    return bool(obj and obj.type in {'MESH','EMPTY','ARMATURE'})


def _target(_self, obj):
    return bool(obj and obj.type == "MESH" and obj.data.shape_keys and obj.data.shape_keys.use_relative)


class ZURA_PG_capture(bpy.types.PropertyGroup):
    page: EnumProperty(items=[
        ("CAPTURE", "Capture", "Track a video or play the sample"),
        ("RETARGET", "Retarget", "Apply a take to your character"),
        ("EXPORT", "Export", "Bring a take into this scene or export it")], default="CAPTURE")
    profile: EnumProperty(name="Profile", items=profiles.PROFILES, default="AUTO")
    parts: BoolProperty(name="Include character parts", default=True,
        description="Copy meshes on the same armature, or direct mesh siblings under the same empty. Animate compatible brows, eyes, teeth and tongue together")
    joints: BoolProperty(name="Animate CC jaw and eyes", default=True,
        description="Drive the exported CC_Base jaw and eye bones on the copy. Disable for a rig whose controls already animate them")
    folder: StringProperty(name="Take folder", subtype="DIR_PATH", description="Folder containing geometry.npz or OpenXR.csv")
    at_playhead: BoolProperty(name="Start at playhead", default=True)
    start: IntProperty(name="First frame", default=1, min=-1048574, max=1048574)
    source_timing: BoolProperty(name="Set scene FPS and range", default=False,
        description="Set the global scene rate and playback range to this capture. Otherwise preserve the current scene timing")
    camera: BoolProperty(name="Add framing camera", default=True,
        description="Add the capture camera without replacing the active camera")
    source: PointerProperty(type=bpy.types.Object, name="Source", poll=_selectable,
        description="Animated face mesh, character root or Zura capture. Leave blank to use the take folder")
    target: PointerProperty(type=bpy.types.Object, name="Target", poll=_selectable,
        description="Pick the other character. The original stays intact")
    align_source: BoolProperty(name="Match source frames", default=True,
        description="Keep the original start frame when transferring between characters")
    head_motion: BoolProperty(name="Head motion", default=False,
        description="Add head rotation relative to the first frame, without translating the body")
    head_bone: StringProperty(name="Head bone", description="Optional head control name. Leave empty to detect")
    gain: FloatProperty(name="Expression", min=0, max=3, soft_max=2, default=1.0,
        description="1 is the original strength. Raise it to exaggerate expressions")
    brow_smoothing: FloatProperty(name="Brow smoothing", min=0, max=2, default=.85,
        description="Smooth brow jitter independently. Zero leaves the original curves unchanged")
    fit_mouth: BoolProperty(name="Match mouth to video", default=True,
        description="Adapt jaw and lip closure to the measured performance and the target mesh, when available")
    adapt_eyes: BoolProperty(name="Calibrate captured eyes", default=True,
        description="Centre gaze and scale clear blinks when reading a Zura take")
    gaze: FloatProperty(name="Eye aim", min=0, max=2, default=1,
        description="Reduce eye movement independently, for instance when the camera is below the face")
    blink: FloatProperty(name="Blink", min=0, max=5, default=1,
        description="Adjust eyelid closure separately from gaze and expression intensity")
    jaw: FloatProperty(name="Jaw opening", min=0, max=3, default=1,
        description="Adjust jaw opening independently from other expressions")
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
    bl_label = "Retarget"
    bl_description = "Bake the take on a separate copy, keeping the source rig and animation intact"
    bl_options = {"REGISTER", "UNDO"}
    refresh: BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        scene = context.scene
        options = scene.zura_face_capture
        previous = context.active_object
        try:
            source, selection = transfer.choose(context, options)
            if self.refresh and not refine.compatible(previous, selection, source, options):
                raise ValueError("Select the retargeted result to update it")
            if not selection or selection.name not in scene.objects:
                raise ValueError("Pick a target character from this scene")
            if source and source.name not in scene.objects:
                raise ValueError("Choose a source character in this scene")
            target = transfer.mesh_for(selection, scene)
            spec = transfer.spec_from_file(options.custom)
            is_bone_map = spec is not None and isinstance(spec.get("bones"), list)
            arm = selection if selection.type == 'ARMATURE' else selection.find_armature()
            if source and (source == selection or (target and transfer.mesh_for(source, scene) == target)):
                raise ValueError("Pick two different characters")
            if not target and not arm:
                raise ValueError("Target needs relative shape keys or a mapped face armature")
            times, values, first = transfer.sample(context, source, options)
            src_mesh = transfer.mesh_for(source, scene) if source else None
            directory = src_mesh.get('zura_take') if src_mesh else (options.folder if not source else "")
            directory = bpy.path.abspath(directory) if directory else ""
            values = refine.adjusted(values, times, options, bool(directory and not spec))
            controls = None
            if arm and not spec and selection.type == "ARMATURE":
                automatic = transfer.rig_mapping(arm, values)
                if automatic["bones"]:
                    spec, is_bone_map = automatic, True
            response = None
            if is_bone_map or not target:
                if not is_bone_map:
                    raise ValueError("No recognised face controls. Choose a face mesh or supply a bone map in Advanced")
                controls = bone_map.load(spec, arm, values)
                target, profile, pairs = arm, "GENERIC", {}
            else:
                if not _target(None, target):
                    raise ValueError("Select a character mesh with relative shape keys")
                profile = _profile(target, options.profile)
                pairs = bridge.mapping(target, values, spec, profile)
                if options.fit_mouth and not spec and directory:
                    measured = articulation.reference(directory, times)
                    driven = bool(profile == "CC" and options.parts and options.joints and character.cc_rig(target))
                    values, response = articulation.fit(target, values, pairs, measured, options.gain,
                                                       options.jaw, driven, profile)
                    if response is not None:
                        pairs = bridge.mapping(target, values, profile=profile)
            rotations = None
            if options.head_motion and directory:
                if not options.parts:
                    raise ValueError("Enable Include character parts for head motion on a separate rig")
                head.validate(target, profile, options.head_bone)
                rotations = head.read(directory, times)
            start = first if first is not None and options.align_source else _placement(options, scene)
            if self.refresh and options.at_playhead and (first is None or not options.align_source):
                # Scrubbing to review a pose must not move the start of the take.
                start = int(previous["zura_start"])
            rate = bridge.scene_rate(scene)
            if not math.isfinite(times[-1]*rate) or start + times[-1]*rate > 1048574:
                raise ValueError("Animation would exceed Blender's frame limit")
            if controls or options.parts:
                obj = character.duplicate_character(scene, target, values, times, pairs, rate,
                    start, options.gain, options.offset, options.joints, profile, controls=controls)
            else:
                obj = bridge.retarget(scene.collection, target, times, pairs, rate, start, options.gain)
                if options.offset:
                    obj.matrix_world.translation.x += max(.01, target.dimensions.x * 1.15)
            obj["zura_profile"] = "Rig controls" if controls else profiles.LABELS[profile]
            obj["zura_samples"] = len(times)
            if rotations is not None:
                try:
                    head.attach(obj, rotations, options.head_bone, start + times*rate, obj.users_collection[0])
                except Exception:
                    refine.discard(obj)
                    raise
            if self.refresh:
                try:
                    refine.swap_actions(previous, obj)
                finally:
                    refine.discard(obj)
                obj = previous
            else:
                refine.tag(obj, selection, source, options)
            obj["zura_lip_fit"] = response or 0.
            options.target = selection
            if source:
                options.source = source
            _select(context, obj)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{obj['zura_profile']} · {obj['zura_channels']} controls · {len(times)} samples on a copy")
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
        _brand(layout)
        layout.row().prop(options, "page", expand=True)
        layout.separator()
        solve_panel.draw_job(layout, context)
        if options.page == "CAPTURE":
            solve_panel.draw(layout, context)
        elif options.page == "RETARGET":
            self.draw_retarget(layout, context, options)
        else:
            layout.label(text="Take folder", icon="FILE_FOLDER")
            layout.prop(options, "folder", text="")
            layout.prop(options, "at_playhead")
            if not options.at_playhead:
                layout.prop(options, "start")
            layout.prop(options, "camera")
            layout.prop(options, "source_timing")
            actions = layout.column()
            actions.enabled = bool(options.folder)
            actions.operator(ZURA_OT_import_take.bl_idname, icon="IMPORT")
            solve_panel.button(actions, "FOLDER", "Open take folder", "FILE_FOLDER")
            solve_panel.button(actions, "EXPORT", "Export BLEND, ABC and FBX", "EXPORT")
            layout.label(text="MetaHuman files are in each new take.")
        layout.separator()
        row = layout.row(align=True)
        _web(row, "Guide", _SITE, "HELP")
        _web(row, "Releases", _RELEASE, "FILE_REFRESH")
        _web(row, "Issues", _RELEASE.rsplit("/", 1)[0]+"/issues", "INFO")


    def draw_retarget(self, layout, context, options):
        src, dst = transfer.choose(context, options)
        col = layout.column(align=True)
        col.scale_y = 1.2
        col.prop(options, "source")
        col.prop(options, "target")
        if not options.source and not options.target and src and dst:
            layout.label(text=src.name + "  →  " + dst.name, icon="RESTRICT_SELECT_OFF")
        if not src:
            row = layout.row(align=True)
            row.prop(options, "folder", text="Take")
            row.operator("zura.sample_curves", text="Sample", icon="PLAY")
        face = transfer.mesh_for(dst, context.scene) if dst else None
        usable = bool((src or options.folder) and dst and src != dst)
        if _target(None, face):
            profile = _profile(face, options.profile)
            names = transfer.key_names(face)
            src_mesh = transfer.mesh_for(src, context.scene) if src else None
            if src_mesh and not src_mesh.get('zura_take') and transfer.key_names(src_mesh):
                fields = set()
                for key in transfer.key_names(src_mesh):
                    fields.update(transfer.source_fields(key) or (key,))
            else:
                fields = transfer.CHANNELS
            values = dict.fromkeys(fields, 1.)
            count = len(profiles.resolve(names, profile, values, bridge.arkit(values)))
            layout.label(text=f"{profiles.LABELS[profile]}  ·  {count} auto matches", icon="SHAPEKEY_DATA")
        elif dst and dst.type == 'ARMATURE':
            layout.label(text="Rig controls", icon="ARMATURE_DATA")
        elif dst:
            layout.label(text="Choose a mesh with expression keys", icon="INFO")
        else:
            layout.label(text="Or select source, then target", icon="INFO")
        if (not src and options.folder) or (src and src.get("zura_take")):
            layout.prop(options, "head_motion")
        row = layout.row()
        row.enabled = usable
        row.scale_y = 1.55
        row.operator(ZURA_OT_retarget.bl_idname, icon="DUPLICATE")
        layout.label(text="Creates an animated copy", icon="CHECKMARK")
        result = context.active_object
        if result and result.get("zura_profile"):
            note = layout.box()
            note.label(text=str(result["zura_profile"]), icon="ACTION")
            note.label(text=f'{result.get("zura_channels",0)} controls  ·  {result.get("zura_samples",0)} samples')
            if "zura_animated_meshes" in result:
                note.label(text=f'{result["zura_animated_meshes"]} meshes  ·  {result.get("zura_animated_joints",0)} joints')
        header, box = layout.panel("zura_refine", default_closed=True)
        header.label(text="Adjust expressions")
        if box:
            for key in ("gain", "brow_smoothing", "gaze", "blink", "jaw"):
                box.prop(options, key, slider=True)
            if not src or src.get("zura_take"):
                box.prop(options, "adapt_eyes")
                box.prop(options, "fit_mouth")
            if refine.compatible(result, dst, src, options):
                box.label(text="Mouth fitted to video" if result.get("zura_lip_fit") else "Direct expression mapping")
                box.operator(ZURA_OT_retarget.bl_idname, text="Update result", icon="FILE_REFRESH").refresh = True
                box.label(text="Replaces the copy’s animation", icon="INFO")
        header, box = layout.panel("zura_advanced", default_closed=True)
        header.label(text="Advanced" + ("  ·  Custom map" if options.custom else ""))
        if box:
            box.prop(options, "profile")
            box.prop(options, "custom")
            if src:
                box.prop(options, "align_source")
            if not src or not options.align_source:
                box.prop(options, "at_playhead")
                if not options.at_playhead:
                    box.prop(options, "start")
            box.prop(options, "parts")
            if options.head_motion:
                arm = dst if dst and dst.type == "ARMATURE" else (face.find_armature() if face else None)
                if arm:
                    box.prop_search(options, "head_bone", arm.data, "bones")
            if _target(None, face) and options.parts and character.cc_rig(face):
                box.prop(options, "joints")
            box.prop(options, "offset")
            box.operator("wm.path_open", text="Prepare a MetaHuman", icon="FILE_FOLDER").filepath = str(
                Path(__file__).parent / "metahuman" / "prepare")


class ZURA_OT_sample_curves(bpy.types.Operator):
    bl_idname = "zura.sample_curves"
    bl_label = "Use sample take"
    bl_description = "Use the included 100-frame performance in this scene without running the solver"

    def execute(self, context):
        import shutil
        path = solve_panel.take_dir()
        shutil.copytree(Path(__file__).parent / "Example", path)
        context.scene.zura_face_capture.folder = str(path)
        return {"FINISHED"}



_CLASSES = (ZURA_PG_capture, ZURA_OT_import_take, ZURA_OT_retarget, ZURA_OT_sample_curves, ZURA_PT_face_capture)


def register():
    global _ICONS
    if not bpy.app.background:
        _ICONS = bpy.utils.previews.new()
        _ICONS.load("zura", str(Path(__file__).with_name("zura.png")), 'IMAGE')
    solve_panel.register()
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.zura_face_capture = PointerProperty(type=ZURA_PG_capture)


def unregister():
    global _ICONS
    if _ICONS is not None:
        bpy.utils.previews.remove(_ICONS)
        _ICONS = None
    solve_panel.unregister()
    del bpy.types.Scene.zura_face_capture
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
