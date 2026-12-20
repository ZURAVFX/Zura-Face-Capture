# SPDX-License-Identifier: GPL-3.0-or-later
"""Local capture worker. No packages are installed into Blender's Python."""
import datetime
import json
import math
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import textwrap
import time
import bpy
from bpy.props import BoolProperty, FloatProperty, PointerProperty, StringProperty, EnumProperty
from . import bridge
from .batch import configure

ROOT = Path(__file__).resolve().parent
BASE = Path(os.getenv("LOCALAPPDATA") or Path.home()/".local"/"share")/"ZURAVFX"/"FaceCapture"
RUNTIME = BASE/"runtime-v1"
PY = RUNTIME/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
WINDOWS = os.name=="nt" and platform.machine().lower() in {"amd64","x86_64"}
TAKES = Path.home()/"Videos"/"Zura Face Capture"
JOB = {}
MESSAGE = ""
ERROR = False

def take_dir():
    return TAKES/(datetime.datetime.now().strftime("%Y%m%d-%H%M%S-")+secrets.token_hex(2))

def is_ready():
    return PY.is_file() and ((RUNTIME/"ready").exists() or not WINDOWS)

def show_head(context, folder):
    data = bridge.read_take(folder)
    old = context.scene
    scene = bpy.data.scenes.new("Zura | "+folder.name)
    try:
        obj = bridge.import_mesh(scene.collection, data)
        context.window.scene = scene
        configure(scene, data)
        scene.zura_face_capture.folder = str(folder)
        scene.zura_video.video = old.zura_video.video
        for key in ("smooth","intensity","stable","start","duration"):
            setattr(scene.zura_video,key,getattr(old.zura_video,key))
        scene.frame_set(1)
        context.view_layer.objects.active = obj
        obj.select_set(True)
        for area in context.screen.areas:
            if area.type=="VIEW_3D":
                sp = area.spaces.active
                sp.shading.type = "SOLID"
                sp.shading.color_type = "MATERIAL"
                sp.camera = scene.camera
                sp.region_3d.view_perspective = "CAMERA"
    except Exception:
        context.window.scene=old
        bpy.data.scenes.remove(scene)
        raise

def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type=="VIEW_3D":
                area.tag_redraw()

def update():
    global MESSAGE, ERROR
    if not JOB: return None
    proc=JOB["proc"]
    try:
        with JOB["log"].open("rb") as log:
            log.seek(max(0,JOB["log"].stat().st_size-12288))
            lines=log.read().decode("utf8","replace").splitlines()
        for line in reversed(lines):
            if line.startswith("{"):
                try:
                    info=json.loads(line)
                    message=info["message"]
                    if not isinstance(message,str): continue
                    MESSAGE=message
                    device=info.get("gmr_device")
                    if device in ("NVIDIA GPU", "CPU"):
                        JOB["gmr_device"]=device
                    value=info.get("progress")
                    if info.get("error"):
                        JOB.pop("progress",None)
                    elif type(value) in (int,float) and math.isfinite(value) and 0<=value<=100:
                        JOB["progress"]=max(JOB.get("progress",0),min(value,99))
                    break
                except (ValueError,KeyError): pass
            if JOB["mode"]=="SETUP" and line.strip():
                MESSAGE=line.strip()[:145]
                break
        code=proc.poll()
        if code is None:
            redraw()
            return .4
        mode=JOB["mode"]
        folder=JOB["folder"]
        if JOB.get("cancel"):
            MESSAGE="Cancelled"
        elif code:
            ERROR=True
            if mode=="EXPORT" or not MESSAGE: MESSAGE="The job failed. Open the log for details."
            elif mode=="SETUP": MESSAGE="Setup failed. "+MESSAGE[-180:]
        elif mode=="SETUP":
            (RUNTIME/"ready").write_text("1")
            MESSAGE="Ready for capture"
        elif mode=="EXPORT":
            MESSAGE="Saved .blend, .abc and .fbx in Blender"
        else:
            MESSAGE="Capture saved in "+str(folder)
            window=next((w for w in bpy.context.window_manager.windows if w.as_pointer()==JOB["window"]),None)
            if window and window.scene.as_pointer()==JOB["scene"] and window.scene == JOB.get("original"):
                with bpy.context.temp_override(window=window):
                    window.scene.zura_face_capture.folder=str(folder)
                    if bpy.context.mode=="OBJECT" and not bpy.app.background:
                        show_head(bpy.context,folder)
                        MESSAGE="Ready. Press Space to play."
                    else:
                        MESSAGE="Ready. Import the animated head in Object Mode."
    except Exception as exc:
        if proc.poll() is None: return .5
        ERROR=True
        MESSAGE="Open the saved take manually. "+str(exc)
    JOB.clear()
    redraw()
    return None

def launch(context, mode):
    global MESSAGE,ERROR
    opts=context.scene.zura_video
    stash=context.scene.zura_face_capture
    folder=None
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("PYTHON","VIRTUAL_ENV","CONDA_"))}
    env['ZURA_FACE_OFFLINE']='1' if mode!='SETUP' else '0'
    env["PYTHONUTF8"]="1"
    env["PYTHONNOUSERSITE"]="1"
    env["PATH"]=str(RUNTIME/"tools")+os.pathsep+env.get("PATH","")
    if mode=="SETUP":
        if not WINDOWS: raise ValueError("Automatic setup requires Windows x64. See the manual setup guide.")
        if not bpy.app.online_access: raise ValueError("Enable Allow Online Access in Blender Preferences > System for setup.")
        python=Path(sys.prefix)/"bin"/"python.exe"
        if not python.exists(): python=Path(sys.executable)
        cmd=[str(python),"-I","-u",str(ROOT/"engine/setup_runtime.py"),str(RUNTIME)]
    elif mode=="EXPORT":
        folder=Path(bpy.path.abspath(stash.folder)).resolve()
        if not (folder/"geometry.npz").is_file(): raise ValueError("Choose a take containing geometry.npz")
        cmd=[bpy.app.binary_path,"-b","--factory-startup","--python-exit-code","1","-P",str(ROOT/"batch.py"),"--",str(folder)]
    else:
        if not is_ready(): raise ValueError("Set up the capture engine first.")
        folder=take_dir()
        folder.parent.mkdir(parents=True,exist_ok=True)
        cmd=[str(PY),"-u",str(ROOT/"capture.py"),"--output",str(folder),"--smooth",str(opts.smooth),
             "--intensity",str(opts.intensity),"--identity","stable" if opts.stable else "dynamic"]
        if mode=="ADJUST":
            src=Path(bpy.path.abspath(stash.folder))
            required=("raw_motion.npz","source.mp4","capture.json")
            if not all((src/f).is_file() for f in required): raise ValueError("Choose a complete capture folder")
            folder.mkdir()
            for f in required: shutil.copy2(src/f,folder/f)
            cmd+=["--reprocess"]
        else:
            video=Path(bpy.path.abspath(opts.video)).resolve()
            if not opts.video or not video.is_file(): raise ValueError("Choose a video file first")
            cmd+=["--input",str(video),"--start",str(opts.start),"--duration",str(opts.duration)]
    BASE.mkdir(parents=True,exist_ok=True)
    log=BASE/"latest.log"
    env["ZURA_FACE_WORKER_LOG"]=str(log)
    with log.open("wb") as stream:
        p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,
            env=env,cwd=ROOT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),start_new_session=os.name!="nt")
    JOB.update(proc=p,mode=mode,folder=folder,window=context.window.as_pointer(),
               scene=context.scene.as_pointer(),original=context.scene,log=log,started=time.monotonic())
    MESSAGE={"SETUP":"Starting the one-time setup…","EXPORT":"Starting the export…",
             "ADJUST":"Starting the local capture engine…","CAPTURE":"Starting the local capture engine…"}[mode]
    ERROR=False
    bpy.app.timers.register(update,first_interval=.15,persistent=True)
    redraw()

class ZURA_PG_video(bpy.types.PropertyGroup):
    video: StringProperty(name="Video",subtype="FILE_PATH")
    start: FloatProperty(name="Start (s)",min=0,default=0,precision=2)
    duration: FloatProperty(name="Length (s)",min=0,default=0,precision=2,description="Zero continues to end of video")
    smooth: FloatProperty(name="Smoothing",min=0,max=5,default=.85,precision=2,description="Gaussian width in frames")
    intensity: FloatProperty(name="Expression",min=0,max=2,default=1)
    stable: BoolProperty(name="Stabilise identity",default=True)

class ZURA_OT_job(bpy.types.Operator):
    bl_idname="zura.face_job"
    bl_label="Zura Face Capture"
    mode: EnumProperty(items=[(m,m.title(),"") for m in ("SETUP","CAPTURE","ADJUST","EXPORT","DEMO","STOP","FOLDER","LOG")])
    def invoke(self,context,event):
        if self.mode in ("SETUP","EXPORT"):
            return context.window_manager.invoke_confirm(self,event,
              title="Set up local capture?" if self.mode=="SETUP" else "Export Blender files?",
              message="Download Python, tools and ~2 GB of Google models?" if self.mode=="SETUP" else "Replace any Capture.blend, .abc and .fbx in this take?",
              confirm_text="Download and install" if self.mode=="SETUP" else "Export")
        return self.execute(context)
    def execute(self,context):
        global MESSAGE,ERROR
        try:
            if self.mode=="STOP":
                if JOB:
                    JOB["cancel"]=True
                    stop()
            elif self.mode=="LOG":
                bpy.ops.wm.path_open(filepath=str(BASE/"latest.log"))
            elif self.mode=="FOLDER":
                value=context.scene.zura_face_capture.folder
                folder=Path(bpy.path.abspath(value)) if value else TAKES
                if not folder.is_dir(): raise ValueError("No saved take yet")
                bpy.ops.wm.path_open(filepath=str(folder.resolve()))
            elif JOB: raise ValueError("Wait for the active job")
            elif self.mode=="DEMO":
                if context.mode!="OBJECT": raise ValueError("Switch to Object Mode first")
                dest=take_dir()
                shutil.copytree(ROOT/"Example",dest)
                context.scene.zura_face_capture.folder=str(dest)
                show_head(context,dest)
                MESSAGE="Sample ready. Press Space to play."
                ERROR=False
            else: launch(context,self.mode)
        except Exception as e:
            self.report({"ERROR"},str(e))
            return {"CANCELLED"}
        return {"FINISHED"}

def stop():
    p=JOB.get("proc")
    if p and p.poll() is None:
        if os.name=="nt":
            subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            import signal
            os.killpg(p.pid,signal.SIGTERM)

def button(layout,mode,text,icon):
    layout.operator("zura.face_job",text=text,icon=icon).mode=mode

def draw_job(layout,context):
    if not JOB: return
    box=layout.box()
    mode=JOB["mode"]
    title={"CAPTURE":"Capturing your video","ADJUST":"Rebuilding your take",
           "SETUP":"Setting up the capture engine","EXPORT":"Exporting your take"}[mode]
    box.label(text="Cancelling…" if JOB.get("cancel") else title,icon="TIME")
    elapsed=max(0,int(time.monotonic()-JOB["started"]))
    box.label(text=f"Elapsed · {elapsed//60}:{elapsed%60:02d}")
    if JOB.get("gmr_device"):
        box.label(text=f"Face solve: {JOB['gmr_device']}")
    if not JOB.get("cancel"):
        width=max(22,int(context.region.width/8)-7)
        for part in textwrap.wrap(MESSAGE[:160],width):
            box.label(text=part)
        if "progress" in JOB:
            value=JOB["progress"]
            box.progress(factor=value/100,type="BAR",text=f"{int(value)}%")
        button(box,"STOP","Cancel","CANCEL")
    if JOB["log"].is_file(): button(box,"LOG","View log","TEXT")


def draw(layout,context):
    v=context.scene.zura_video
    group=layout.column()
    group.enabled=not JOB
    button(group,"DEMO","Play sample take","PLAY")
    ready=is_ready()
    if ready:
        group.label(text="Ready to capture", icon="CHECKMARK")
        if WINDOWS:
            button(group,"SETUP","Verify or repair setup","PREFERENCES")
            from .compliance.verify_models import SPEECH, cache_roots, local_path
            if not local_path(cache_roots(), SPEECH).is_file():
                group.label(text="Verify setup for lip tracking", icon="INFO")
    else:
        setup=group.box()
        setup.label(text="Capture setup required", icon="INFO")
        setup.label(text="The sample works without setup.")
        if WINDOWS:
            if bpy.app.online_access:
                setup.label(text="1. Online access is enabled.")
            else:
                setup.label(text="1. Enable Allow Online Access")
                setup.label(text="    in Preferences > System.")
            action=setup.column()
            action.scale_y=1.3
            button(action,"SETUP","2. Set up capture engine","PREFERENCES")
            setup.label(text="    One-time download: about 2 GB.")
            setup.label(text="3. Pick a video and capture.")
        else:
            setup.label(text="Use the manual setup guide.")
    group.separator()
    group.label(text="Video to animation",icon="TRACKER")
    group.prop(v,"video",text="")
    group.prop(v,"start")
    group.prop(v,"duration")
    group.label(text="0 seconds uses the full clip")
    group.prop(v,"smooth",slider=True)
    group.prop(v,"intensity",slider=True)
    group.prop(v,"stable")
    if ready:
        controls=group.column()
        controls.scale_y=1.3
        button(controls,"CAPTURE","Capture performance","REC")
        if context.scene.zura_face_capture.folder:
            button(controls,"ADJUST","Rebuild as new take","FILE_REFRESH")
    if MESSAGE and not JOB:
        box=layout.box()
        box.alert=ERROR
        for part in textwrap.wrap(MESSAGE[:240],max(22,int(context.region.width/8)-7)):
            box.label(text=part)
        if (BASE/"latest.log").is_file(): button(box,"LOG","View log","TEXT")
    layout.separator()

def register():
    bpy.utils.register_class(ZURA_PG_video)
    bpy.utils.register_class(ZURA_OT_job)
    bpy.types.Scene.zura_video=PointerProperty(type=ZURA_PG_video)

def unregister():
    if bpy.app.timers.is_registered(update): bpy.app.timers.unregister(update)
    stop()
    JOB.clear()
    del bpy.types.Scene.zura_video
    bpy.utils.unregister_class(ZURA_OT_job)
    bpy.utils.unregister_class(ZURA_PG_video)
