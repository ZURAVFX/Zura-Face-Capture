import json,sys,tempfile,time,zipfile
from pathlib import Path
from types import SimpleNamespace
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp)
 z=Path(sys.argv[sys.argv.index('--')+1])
 with zipfile.ZipFile(z) as f: f.extractall(root/'zura_face_capture')
 sys.path.insert(0,tmp)
 from zura_face_capture import solve_panel as panel
 class Layout:
  def __init__(self, output): self.out=output
  def box(self): return self
  def label(self,**kw): self.out.append(kw['text'])
  def progress(self,**kw): self.out.append(('bar',kw['factor'],kw['text']))
  def operator(self,op,**kw): self.out.append(kw['text']); return SimpleNamespace()
 def ui():
  out=[]
  panel.draw_job(Layout(out),SimpleNamespace(region=SimpleNamespace(width=340)))
  return out
 log=root/'job.log'
 log.touch()
 child=SimpleNamespace(code=None,poll=lambda: child.code)
 panel.JOB.update(proc=child,log=log,mode='CAPTURE',folder=root/'take',started=time.monotonic()-4)
 panel.MESSAGE='Starting the local capture engine…'
 assert 'Capturing your video' in ui() and 'Elapsed · 0:04' in ui()
 assert not any(isinstance(x,tuple) for x in ui())
 log.write_text(json.dumps({'progress':31,'message':'Loading the GNM Head model'})+'\n',encoding='utf8')
 assert panel.update()==.4 and ('bar',.31,'31%') in ui()
 log.write_text(json.dumps({'progress':55,'message':'Solving frame 50 of 100'})+'\n',encoding='utf8')
 panel.update()
 assert 'Solving frame 50 of 100' in ui() and ('bar',.55,'55%') in ui()
 panel.JOB['cancel']=True
 assert 'Cancelling…' in ui() and 'Cancel' not in ui()
 child.code=1
 assert panel.update() is None and panel.MESSAGE=='Cancelled' and not ui()
 child.code=1
 log.write_text(json.dumps({'error':True,'message':'A model file is missing.'})+'\n',encoding='utf8')
 panel.JOB.update(proc=child,log=log,mode='CAPTURE',folder=root/'take',started=time.monotonic())
 assert panel.update() is None and panel.ERROR and panel.MESSAGE=='A model file is missing.'
 print('PASS | Immediate startup with elapsed, actual worker progress, cancellation and errors')