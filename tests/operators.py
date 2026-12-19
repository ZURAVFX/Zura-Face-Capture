# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise both operators using the source or an extracted extension ZIP."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile
import bpy
import numpy as np

root = Path(__file__).resolve().parents[1]
args = sys.argv[sys.argv.index("--")+1:]
take = Path(args[0]).resolve()
with TemporaryDirectory() as scratch:
    tmp = Path(scratch)
    if len(args) > 1:
        with zipfile.ZipFile(args[1]) as archive:
            archive.extractall(tmp/"zura_face_capture")
        sys.path.insert(0, scratch)
    else:
        sys.path.insert(0, str(root))
    import zura_face_capture as ext
    ext.register()
    scene = bpy.context.scene
    options = scene.zura_face_capture
    options.folder = str(take)
    original = bpy.context.active_object
    cam = scene.camera
    first = len(scene.objects)
    scene.frame_set(22)
    scene.render.fps = 24
    scene.render.fps_base = 1
    scene.frame_end = 282
    assert bpy.ops.zura.import_face_capture() == {"FINISHED"}
    assert scene.camera == cam and len(scene.objects) == first+2 and scene.frame_end == 282
    assert scene.render.fps == 24 and scene.frame_current == 22
    data = ext.bridge.read_take(take)
    obj = bpy.context.active_object
    assert obj["zura_start"] == 22
    assert len(obj.data.shape_keys.key_blocks) == len(data["verts"])
    assert abs(obj["zura_end"] - (22 + 24*(len(data["verts"])-1)/data["fps"])) < .001
    obj2 = original
    obj2.shape_key_add(name="Basis")
    for name in ("eyeBlinkLeft", "jawOpen", "Smile.R", "cheek_raiser_l", "mouthFunnel", "Unmapped"):
        key = obj2.shape_key_add(name=name, from_mix=False)
        key.data[0].co.x += .5
    keys = obj2.data.shape_keys
    keys.key_blocks["jawOpen"].value = .87
    keys.key_blocks["jawOpen"].keyframe_insert("value", frame=22)
    action = keys.animation_data.action
    keys.key_blocks["Smile.R"].driver_add("value").driver.expression = "0.21"
    keymap = tmp/"custom.json"
    keymap.write_text(json.dumps({"Smile.R": "lip_corner_puller_r"}))
    options.target = obj2
    options.custom = str(keymap)
    options.gain = 1.25
    options.at_playhead = False
    options.start = 41
    assert bpy.ops.zura.retarget_face_capture() == {"FINISHED"}
    result = bpy.context.active_object
    assert result != original and result.data != original.data
    assert keys.animation_data.action == action and len(keys.animation_data.drivers) == 1
    assert abs(keys.key_blocks["jawOpen"].value-.87) < 1e-5
    assert result.location.x > original.location.x
    res = result.data.shape_keys
    assert res.animation_data.action != action and len(res.animation_data.drivers) == 0
    times, source = ext.bridge.channels(take/"OpenXR.csv")
    expected = {"eyeBlinkLeft": source["eyes_closed_l"], "jawOpen": source["jaw_drop"],
                "Smile.R": source["lip_corner_puller_r"], "cheek_raiser_l": source["cheek_raiser_l"],
                "mouthFunnel": np.mean([source[f"lip_funneler_{s}"] for s in ("lb", "lt", "rb", "rt")], axis=0)}
    for i, second in enumerate(times):
        t = 41 + second * 24
        scene.frame_set(int(t), subframe=t-int(t))
        for name, samples in expected.items():
            assert abs(res.key_blocks[name].value - min(samples[i]*1.25, 1)) < 1e-4, (i, name)
    options.camera = False
    options.source_timing = True
    assert bpy.ops.zura.import_face_capture() == {"FINISHED"}
    assert scene.frame_start == 41 and scene.frame_end == 40+len(times)
    assert abs(ext.bridge.scene_rate(scene)-float(data["fps"])) < .0001
    ext.unregister()
    print("PASS | Import, custom mapping, gain, frame timing, original animation and driver preservation")
