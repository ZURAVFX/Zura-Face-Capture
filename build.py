"""Run python build.py to package the installable extension from source."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
root = Path(__file__).resolve().parent
src = root/'zura_face_capture'
with ZipFile(root/'Zura-Face-Capture.zip', 'w', compression=ZIP_DEFLATED, compresslevel=3) as archive:
    for f in sorted(src.rglob('*')):
        if f.is_file() and not f.is_symlink() and '__pycache__' not in f.parts and f.suffix not in ('.pyc','.log','.zip'):
            archive.write(f, f.relative_to(src))

