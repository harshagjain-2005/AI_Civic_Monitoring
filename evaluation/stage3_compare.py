"""Same-session Stage 2 vs Stage 3 benchmark using the local pre-edit snapshot."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from garbage_monitoring.video_features import digest


def reference(out):
    source = Path("outputs/stage3/checkpoint")
    hashes = json.loads((source/"source.json").read_bytes())
    protected = json.loads((source/"protected.json").read_bytes())
    with zipfile.ZipFile(source/"source.zip") as archive:
        for name in archive.namelist():
            if not name.startswith(("backend/", "config/", "tests/", "evaluation/", "garbage_monitoring/", "frontend/")):
                continue
            target = (out/name).resolve()
            assert target.is_relative_to(out)
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as f:
                f.write(archive.read(name))
            assert digest(target)==hashes[name]
    for name in protected:
        if name.startswith(("models/detectors/","videos/demo_videos/")) or (
                name.startswith("models/garbage_monitoring/") and not name.endswith("b3357e.pth")):
            assert digest(Path(name))==protected[name]
            (out/name).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(name, out/name)


def main(out):
    out = out.resolve()
    assert out.is_relative_to(Path("outputs").resolve())
    out.mkdir(exist_ok=False)
    prior = out/"before"
    prior.mkdir()
    reference(prior)
    env = dict(os.environ,EVALUATION_CRF="21",EVALUATION_PROFILE="stage1",EVALUATION_JITTER="0")
    for cwd,folder in [(prior,Path("outputs/control")), (Path.cwd(),out/"after")]:
        path = cwd/folder
        for module in ("evaluation.evidence_stage2","evaluation.evidence_verify"):
            subprocess.run([sys.executable,"-B","-u","-m",module,str(folder)],cwd=cwd,env=env,check=True)
        print(path,flush=True)


if __name__=="__main__":
    main(Path(sys.argv[1]))

