# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the full extension's sample operator from its public ZIP in a clean process."""
import tempfile,sys,zipfile
from pathlib import Path
import bpy

with tempfile.TemporaryDirectory() as scratch:
    base = Path(scratch)
    with zipfile.ZipFile(sys.argv[sys.argv.index("--")+1]) as package:
        package.extractall(base/"zura_face_capture")
    sys.path.insert(0, scratch)
    import zura_face_capture as ext
    ext.register()
    ext.solve_panel.TAKES = base/"takes"
    old = bpy.context.scene
    camera = old.camera
    assert bpy.ops.zura.face_job(mode="DEMO") == {"FINISHED"}
    scene = bpy.context.scene
    assert scene != old and old.camera == camera and len(old.objects) == 3
    assert len(scene.objects) == 2 and scene.frame_end == 100
    assert scene.render.fps == 10 and scene.camera.name.startswith("Zura")
    obj = next(o for o in scene.objects if o.type == "MESH")
    scene.frame_set(46)
    assert obj.data.shape_keys.key_blocks["Sample 00046"].value == 1
    assert len(obj.data.materials) == 8
    assert (Path(scene.zura_face_capture.folder)/"OpenXR.csv").exists()
    print("PASS | Sample opens in an independent 100-frame scene, calibrated camera, 8 materials")
    ext.unregister()
