"""Private fixed-path artifact storage. Never accept a filename from HTTP."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from django.conf import settings
from .assessment_demo_logic import DemoRejected
from .integrated_counselling_logic import projection

MAX_BYTES=4*1024*1024


def demo_path():
    base=Path(settings.BASE_DIR).resolve()
    folder=base/".careerdon_demo"
    path=folder/"integrated_counselling.json"
    if folder.is_symlink() or path.is_symlink():
        raise DemoRejected("Demonstration artifact may not be a symlink.")
    return path


def read_demo():
    try:
        path=demo_path()
        with path.open("rb") as f:
            raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise DemoRejected("The saved demonstration exceeds its size limit.")
        data=json.loads(raw)
        return projection(data),data["report_sha256"]
    except FileNotFoundError:
        return None,None
    except (OSError,ValueError,TypeError,RecursionError) as exc:
        if isinstance(exc,DemoRejected): raise
        raise DemoRejected("The saved demonstration is invalid. Regenerate it using the local command.") from exc


def write_demo(data, *, refresh=False):
    projection(data)
    path=demo_path()
    raw=(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
    if len(raw)>MAX_BYTES:
        raise DemoRejected("Demonstration artifact exceeds its size limit.")
    if path.exists() and not refresh:
        raise DemoRejected("A demonstration already exists. Use --refresh to replace it after successful validation.")
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with NamedTemporaryFile(dir=path.parent,prefix="integrated-",suffix=".tmp",delete=False) as f:
            temp=Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if refresh:
            os.replace(temp,path)
        else:
            # Atomic create without replacing any existing report. NTFS supports hard links.
            os.link(temp,path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return path
