"""Local dry run. Substitute only Colab I/O, installs and the already executed fit."""
import ast
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path("outputs/advanced")
os.environ["MPLBACKEND"]="Agg"


def test(kind,idx):
    path=ROOT/"packages"/idx["zip"]
    notebook=Path(idx["notebook"])
    assert hashlib.sha256(notebook.read_bytes()).hexdigest()==idx["notebook_sha256"]
    doc=json.loads(notebook.read_text(encoding="utf8"))
    assert doc["nbformat"]==4
    obj=kind=="boxes"
    reference=ROOT/("detector" if obj else "group")/"export"
    with tempfile.TemporaryDirectory() as tmp:
        exports=[]
        files=SimpleNamespace(upload=lambda:{path.name:path.read_bytes()},download=exports.append)
        sys.modules["google.colab"]=SimpleNamespace(files=files)
        scope={}
        run=subprocess.run
        steps=[]
        def local(args,*a,**kw):
            if args[1:3]==["-m","pip"] and "install" in args:
                steps.append("skip_install")
                return subprocess.CompletedProcess(args,0)
            if "-m" in args and any(str(s).startswith("training.advanced") for s in args):
                assert args[-2:]==[str(scope["dataset"]),str(scope["out"])]
                steps.append("use_local_fit")
                shutil.copytree(reference,scope["out"]/"export")
                return subprocess.CompletedProcess(args,0)
            return run(args,*a,**kw)
        with patch.object(subprocess,"run",side_effect=local):
            for c in doc["cells"]:
                if c["cell_type"]!="code":
                    continue
                text="".join(c["source"])
                ast.parse(text)
                exec(compile(text.replace("/content",Path(tmp).as_posix()),str(notebook),"exec"),scope)
        assert len(exports)==1 and steps==["skip_install","use_local_fit"]
        with ZipFile(exports[0]) as z:
            expected={"precision_recall.png","manifest.json","environment.txt"}
            assert not z.testzip() and expected.issubset(z.namelist())
            assert z.read("best.pt" if obj else "iwdd_advanced.pt")==scope["checkpoint"].read_bytes()
            return dict(files=z.namelist(),steps=steps,sha256=idx["sha256"])


if __name__=="__main__":
    index=json.loads((ROOT/"packages/index.json").read_bytes())
    results={kind:test(kind,idx) for kind,idx in index.items()}
    (ROOT/"notebook_check.json").write_text(json.dumps(results,indent=1))
    print("PASS local notebook dry run",list(results))
