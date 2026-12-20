from pathlib import Path
from types import SimpleNamespace
import sys,tempfile,zipfile
import bpy
package=Path(sys.argv[sys.argv.index('--')+1])
with tempfile.TemporaryDirectory() as wd:
 with zipfile.ZipFile(package) as z: z.extractall(Path(wd)/'zura_face_capture')
 sys.path.insert(0,wd)
 from zura_face_capture import solve_panel as panel
 class Layout:
  def __init__(self, events): self.events=events
  def column(self): return Layout(self.events)
  def box(self): return Layout(self.events)
  def label(self,**kw): self.events.append(kw['text'])
  def operator(self,op,**kw): self.events.append(kw['text']); return SimpleNamespace()
  def separator(self): pass
  def prop(self,*args,**kwargs): pass
 ctx=SimpleNamespace(scene=SimpleNamespace(zura_video=object(),zura_face_capture=SimpleNamespace(folder='')))
 panel.WINDOWS=True
 panel.PY=Path(wd)/'runtime'/'python.exe'
 panel.RUNTIME=panel.PY.parent
 steps=[]
 panel.draw(Layout(steps),ctx)
 assert 'Play sample take' in steps and 'Capture setup required' in steps
 assert any(t.startswith('1. ') for t in steps) and '2. Set up capture engine' in steps
 assert '3. Pick a video and capture.' in steps and 'Capture performance' not in steps
 if not bpy.app.online_access: assert '1. Enable Allow Online Access' in steps
 panel.RUNTIME.mkdir()
 panel.PY.touch()
 (panel.RUNTIME/'ready').touch()
 ready=[]
 panel.draw(Layout(ready),ctx)
 assert 'Ready to capture' in ready and 'Capture performance' in ready and 'Capture setup required' not in ready
 print('PASS | Numbered setup, sample available, capture action after readiness')