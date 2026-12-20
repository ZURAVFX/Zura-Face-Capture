# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in a fresh Blender with --background --factory-startup --disable-autoexec."""
import math
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zura_face_capture import bone_map

scene = bpy.context.scene
data = bpy.data.armatures.new('Facial rig')
rig = bpy.data.objects.new('Facial rig', data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
for name in ['jaw', 'brow.L', 'controller "R"', 'twist']:
    b = data.edit_bones.new(name)
    b.tail.y = 1.0
bpy.ops.object.mode_set(mode='OBJECT')
pb = rig.pose.bones
pb['jaw'].rotation_mode = 'QUATERNION'
pb['twist'].rotation_mode = 'AXIS_ANGLE'
pb['brow.L'].rotation_mode = 'ZXY'
pb['brow.L'].rotation_euler.x = .125
pb['brow.L'].location.y = .025
ctrl = 'controller "R"'
pb[ctrl]['blink"R'] = .1
rig['jaw intensity'] = .05
rig['unrelated'] = .6
rig.keyframe_insert('["unrelated"]', frame=1)
rig['unrelated'] = .9
rig.keyframe_insert('["unrelated"]', frame=21)
rig.keyframe_insert('["jaw intensity"]', frame=1)
original = rig.animation_data.action
scene.frame_set(1)
times = np.array([0., .5, 1.])
src = {'jaw_drop': np.array([0., 1., .5]), 'eyes_closed_r': np.array([.1, .3, .2])}
rows = [
    dict(bone='jaw', path='rotation_euler', axis='X', scale=.47, channel='jaw_drop'),
    dict(bone='twist', path='rotation_euler', axis='Z', scale=.29, channel='jaw_drop'),
    dict(bone='brow.L', path='rotation_euler', axis='X', scale=-.3, channel='jaw_drop'),
    dict(bone='brow.L', path='location', axis='Y', scale=.011, channel='jaw_drop'),
    dict(bone='brow.L', path='location', axis='Y', scale=-.01, channel='eyes_closed_r'),
    dict(bone='brow.L', path='scale', axis='Z', scale=-.5, channel='jaw_drop'),
    dict(bone=ctrl, path='property', property='blink"R', channel='eyes_closed_r'),
    dict(path='property', property='jaw intensity', scale=.7, channel='jaw_drop'),
]
spec = {'bones': rows}
maps = bone_map.load(spec, rig, src)


def fails(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError('Bad mapping accepted')


for override in [dict(bone='absent'), dict(axis='Z+'), dict(path='custom.foo'),
                 dict(channel='bad'), dict(scale=float('inf')), dict(code='x'),
                 dict(path='property', property='missing')]:
    fails(lambda: bone_map.load({'bones':[rows[0] | override]}, rig, src))
fails(lambda: bone_map.apply(rig, maps, times, 20, 1, .5))
clone = rig.copy()
clone.data = rig.data.copy()
scene.collection.objects.link(clone)
assert clone.animation_data.action == original
fails(lambda: bone_map.apply(clone, maps, times[:-1], 20, 1, .5))
assert clone.animation_data.action == original
assert bone_map.apply(clone, maps, times, 20, 1, .5) == len(rows)
assert rig.animation_data.action == original != clone.animation_data.action
cp = clone.pose.bones
for frame, jaw, blink in [(1, 0., .05), (6, .25, .1), (11, .5, .15), (21, .25, .1)]:
    scene.frame_set(frame)
    assert math.isclose(cp['jaw'].rotation_quaternion.angle, jaw*.47, abs_tol=2.e-5)
    assert math.isclose(cp['twist'].rotation_axis_angle[0], jaw*.29, abs_tol=2.e-5)
    assert math.isclose(cp['brow.L'].rotation_euler.x, .125-.3*jaw, abs_tol=1.e-6)
    assert math.isclose(cp['brow.L'].location.y, .025+.011*jaw-.01*blink, abs_tol=1.e-6)
    assert math.isclose(cp['brow.L'].scale.z, 1.-.5*jaw, abs_tol=1.e-6)
    assert math.isclose(cp[ctrl]['blink"R'], .1+blink, abs_tol=1.e-6)
    assert math.isclose(clone['jaw intensity'], .05+.7*jaw, abs_tol=1.e-6)
    assert math.isclose(clone['unrelated'], rig['unrelated'], abs_tol=1.e-6)
    assert math.isclose(rig['jaw intensity'], .05, abs_tol=1.e-6)
    assert pb['jaw'].rotation_quaternion.angle == 0.
    assert math.isclose(pb['brow.L'].location.y, .025, abs_tol=1.e-6)
unanimated = rig.copy()
unanimated.data = data.copy()
unanimated.animation_data_clear()
scene.collection.objects.link(unanimated)
assert bone_map.apply(unanimated, maps, times, 20, 1, 1.) == len(rows)
scene.frame_set(11)
assert math.isclose(unanimated['jaw intensity'], .75, abs_tol=1.e-6)
driver = pb['brow.L'].driver_add('location', 1)
driver.driver.expression = '0.0'
fails(lambda: bone_map.load(spec, rig, src))
print('PASS | Bone controls, mixed rotation modes, object and bone properties, driver conflict, rollback and preserved original')
