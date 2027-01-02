"""Private reference file, not a serving snapshot. No write path during web requests."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from django.conf import settings
from .interactive_demo_logic import validate_catalog

MAX_BYTES = 5_000_000

def artifact_path():
    directory=Path(settings.BASE_DIR)/".careerdon_demo"
    target=directory/"interactive_counselling.json"
    if directory.is_symlink() or target.is_symlink():
        raise ValueError("Reference artifact cannot use symbolic links.")
    return target

def read_artifact():
    path=artifact_path()
    with path.open("rb") as f:
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("Reference artifact exceeds size limit.")
    doc=json.loads(raw.decode("utf-8"))
    return doc,validate_catalog(doc)

def write_artifact(doc, *, refresh=False):
    validate_catalog(doc)
    path=artifact_path()
    if path.exists() and not refresh:
        raise FileExistsError("Reference artifact already exists; use --refresh to rebuild.")
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    raw=json.dumps(doc,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(raw)>MAX_BYTES:
        raise ValueError("Reference artifact exceeds size limit.")
    tmp=None
    try:
        with NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if refresh:
            os.replace(tmp,path)
        else:
            os.link(tmp,path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return path
