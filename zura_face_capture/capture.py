# SPDX-License-Identifier: GPL-3.0-or-later
"""Run outside Blender to isolate ML dependencies."""
import json
from pathlib import Path
import shutil, sys
if __name__=='__main__':
    print(json.dumps({"message":"Starting the local capture engine…"}),flush=True)
    try:
        from engine.__main__ import main,report
        root=Path(__file__).resolve().parent
        dest=Path(sys.argv[sys.argv.index('--output')+1]).resolve()
        # The model cache is installed by the explicit setup action.
        from compliance.verify_models import cache_roots,local_path
        manifest=json.loads((root/'compliance/models.json').read_text('utf8'))
        for item in manifest:
            p=local_path(cache_roots(),item)
            if not p.is_file() or p.stat().st_size!=item['bytes']:
                raise ValueError('Run setup to download missing model files first.')
        main()
        for f in ('Apache-2.0.txt','THIRD_PARTY_NOTICES.md'):
            shutil.copy2(root/f,dest/f)
        try:
            from metahuman import export
            export(dest)
        except Exception as exc:
            (dest/'MetaHuman-error.txt').write_text(str(exc),encoding='utf8')
        report(100,'Capture and export complete')
    except Exception as exc:
        import traceback
        traceback.print_exc()
        message="Out of memory. Close other applications and trim the clip." if isinstance(exc,MemoryError) else str(exc) or type(exc).__name__
        print(json.dumps({"message":message,"error":True}),flush=True)
        sys.exit(1)


