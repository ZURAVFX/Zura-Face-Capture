# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""No private assets required. Exercise the evaluated joint and a real captured take."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import zura_face_capture as ext

ext.register()
scene=bpy.context.scene
scene.render.fps=10
scene.render.fps_base=1
take=Path(ext.__file__).parent/'Example'
times, source=ext.bridge.channels(take/'OpenXR.csv')
rot=ext.head.read(take,times)
assert len(rot)==len(times)
assert abs(rot[0].w-1)<1e-5
assert max(q.angle for q in rot)>.02
measurements=ext.articulation.reference(take,times)
assert measurements.shape==(100,2)
with TemporaryDirectory() as folder:
    f=Path(folder)
    (f/'speech.csv').write_text("Seconds,Opening,Width"+chr(10)+"0,.2,1"+chr(10)+"1,nan,0")
    assert ext.articulation.reference(f,times) is None
    np.savez(f/'motion.npz',fps=10.,rotations=np.zeros((2,4,3)))
    try:
        ext.head.read(f,times)
    except ValueError:
        pass
    else:
        raise AssertionError("Accepted different frame counts")
bpy.ops.object.armature_add()
rig=bpy.context.object
rig.data.bones[0].name='Head'
rig['jawOpen']=0.0
opts=scene.zura_face_capture
opts.folder=str(take)
opts.target=rig
opts.head_motion=True
assert bpy.ops.zura.retarget_face_capture()=={'FINISHED'}
out=bpy.context.active_object
assert out!=rig and len(rig.pose.bones['Head'].constraints)==0
def rotation():
    return out.pose.bones['Head'].matrix.to_quaternion()
scene.frame_set(1)
first=rotation()
frame=1+int(np.argmax([q.angle for q in rot]))
scene.frame_set(frame)
pose=rotation()
assert first.rotation_difference(pose).angle>.02
count=len(scene.objects)
for enabled, expected in [(False,first),(True,pose)]:
    opts.head_motion=enabled
    assert bpy.ops.zura.retarget_face_capture(refresh=True)=={'FINISHED'}
    assert len(scene.objects)==count
    assert abs(abs(rotation().dot(expected))-1)<1e-5
assert not rig.animation_data and rig['jawOpen']==0.
ext.unregister()
print('PASS | Relative head rotation, evaluated motion, round trip, original preservation and malformed data')
