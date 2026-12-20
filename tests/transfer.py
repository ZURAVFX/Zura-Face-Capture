# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Background Blender test for source/target retargeting and non-destructive failures."""
import sys
from pathlib import Path
import bpy
import numpy as np
import json
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import zura_face_capture as ext

ext.register()
sc=bpy.context.scene
opts=sc.zura_face_capture
ctx=bpy.context
sc.render.fps=24
def make(name,keys):
    data=bpy.data.meshes.new(name)
    data.from_pydata([(0,0,0),(0,1,0),(1,1,0)],[],[(0,1,2)])
    obj=bpy.data.objects.new(name,data)
    sc.collection.objects.link(obj)
    obj.shape_key_add(name="Basis")
    for k in keys:
        shape=obj.shape_key_add(name=k,from_mix=False)
        shape.data[0].co.z=.25
    return obj
def run():
    assert bpy.ops.zura.retarget_face_capture()=={'FINISHED'}
    return ctx.active_object
def reject(snippet):
    old=set(sc.objects)
    try:
        status=bpy.ops.zura.retarget_face_capture()
        assert status=={'CANCELLED'}
    except RuntimeError as e:
        assert snippet.lower() in str(e).lower(),str(e)
    assert old==set(sc.objects)
def value(obj,name):
    return obj.data.shape_keys.key_blocks[name].value
src=make("Source",["eyeBlinkLeft","jawOpen","mouthSmileRight","MouthFunnel","Odd"])
values=[.7,.6,.42,.29,.25]
for k,v in zip(src.data.shape_keys.key_blocks[1:],values):
    k.value=0
    k.keyframe_insert("value",frame=9)
    k.value=v
    k.keyframe_insert("value",frame=19)
dst=make("Face",["Eye_Blink_L","Jaw_Open","Mouth_Smile_R","Mouth_Funnel_Up_R","Odd"])
before_values = [k.value for k in dst.data.shape_keys.key_blocks]
bpy.ops.object.select_all(action='DESELECT')
src.select_set(True);dst.select_set(True)
ctx.view_layer.objects.active=dst
sc.frame_set(12,subframe=.25)
out=run()
assert sc.frame_current==12 and abs(sc.frame_subframe-.25)<1e-5,sc.frame_subframe
assert out["zura_samples"]==11 and out["zura_channels"]==5
assert out['zura_start']==9 and out['zura_end']==19
assert out!=dst and out.data!=dst.data and not dst.data.shape_keys.animation_data
sc.frame_set(19)
for key,v in zip(dst.data.shape_keys.key_blocks[1:],values):
    assert abs(value(out,key.name)-v)<1.e-5,(key.name,value(out,key.name))
initial_count = len(sc.objects)
for strength in (.3, 1.2, 1.):
    opts.gain = strength
    assert bpy.ops.zura.retarget_face_capture(refresh=True)=={'FINISHED'}
    assert len(sc.objects)==initial_count and ctx.active_object==out
    assert abs(value(out,'Jaw_Open')-.6*strength)<1.e-5
    assert [k.value for k in dst.data.shape_keys.key_blocks] == before_values
signal=np.array([0., .9, .1, .8, .05, .7, .2])
fields={'brow_lowerer_l': signal, 'jaw_drop': signal, 'eyes_closed_l': signal}
smooth=ext.refine.adjusted(fields,np.arange(7)/30,opts)
assert np.std(np.diff(smooth['brow_lowerer_l'])) < .2*np.std(np.diff(signal))
assert np.array_equal(signal,smooth['jaw_drop']) and np.array_equal(signal,smooth['eyes_closed_l'])
assert np.array_equal(signal,ext.refine.smooth_brows(signal,np.arange(7)/30,0))
for names in [
    ['CTRL_expressions_eyeBlinkL','CTRL_expressions_jawOpen','CTRL_expressions_mouthCornerPullR'],
    ['Fcl_EYE_Close_L','MouthOpen','Smile.R'],
    ['A14_Eye_Blink_Left','A25_Jaw_Open','A38_Mouth_Smile_Right'],
    ['VRC.blink_left','eCTRLJawOpen','Faceit_mouthSmile.R'],
    ['EyesClosed_L','OpenJaw','SmileRight'],
    ['Eye_Blink_L','Jaw_Open','Mouth_Corner_Pull_R'],
]:
    opts.source=src
    opts.target=make("Receiver",names)
    o=run()
    for k,v in zip(names,values):
        assert abs(value(o,k)-v)<1.e-5,(k,value(o,k),v)
opts.source=src;opts.target=src
reject("different")
opts.target=make('No match',['badkey'])
reject("matching")
opts.source=dst;opts.target=src
reject("no shape key animation")
opts.source=src
rigdata=bpy.data.armatures.new("Face control rig")
rig=bpy.data.objects.new("Rig",rigdata)
sc.collection.objects.link(rig)
rig["jawOpen"]=0.
child=make("Driven",["CustomJaw"])
child.parent=rig
driver=child.data.shape_keys.key_blocks["CustomJaw"].driver_add("value").driver
driver.type='AVERAGE'
var=driver.variables.new();var.type='SINGLE_PROP';var.targets[0].id=rig;var.targets[0].data_path='["jawOpen"]'
opts.target=rig
out=run()
sc.frame_set(19)
assert out.type=='ARMATURE' and out!=rig and len(out.children)==1
assert abs(out["jawOpen"]-.6)<1e-5
assert out.children[0].data.shape_keys!=child.data.shape_keys
assert abs(value(out.children[0],'CustomJaw')-.6)<1e-5
assert value(child,'CustomJaw')==0 and rig["jawOpen"]==0
with TemporaryDirectory() as td:
    p=Path(td)/'custom.json'
    p.write_text(json.dumps({"bones":[{"path":"property","property":"jawOpen","channel":"jaw_drop","scale":.5}]}))
    opts.custom=str(p)
    mapped=run()
    assert abs(mapped["jawOpen"]-.3)<1e-5
    p.write_text('{"bones":[{"property":"missing","path":"property","channel":"jaw_drop"}]}')
    reject("float property")
ext.unregister()
print("PASS | selection, source timing, 6 naming sets, named rig drivers, maps and cancellation")
