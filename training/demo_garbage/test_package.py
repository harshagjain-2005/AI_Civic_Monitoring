"""Offline checks for the actual generated Colab package. Never invoke model training."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

from .build import DATASET
from .demo_data import match, sha, stats, validate
from .demo_train import Snapshots, config
from .package import NOTEBOOK, PACKAGE


class TestDemo(unittest.TestCase):
    def test_actual_notebook_and_extraction(self):
        cells = json.loads(NOTEBOOK.read_bytes())["cells"]
        code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
        for cell in code:
            compile(cell,"notebook","exec")
        self.assertIn('drive.mount("/content/drive")',code[1])
        self.assertIn("files.download(str(checkpoint))",code[-1])
        self.assertIn("torch.cuda.is_available()",code[0])
        with zipfile.ZipFile(PACKAGE) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read(NOTEBOOK.name),NOTEBOOK.read_bytes())
            fingerprint = hashlib.sha256(z.read("SHA256SUMS.json")).hexdigest()
            self.assertIn(fingerprint,code[0])
            self.assertEqual([n for n in z.namelist() if n.endswith(".pt")],["yolo26n.pt"])
            self.assertFalse(any(n.endswith(".mp4") for n in z.namelist()))
        functions = [n for n in ast.parse(code[1]).body if isinstance(n,ast.FunctionDef)]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            cache = tmp/"drive"/"cached.zip"
            cache.parent.mkdir()
            ns = dict(EXPECTED=fingerprint,hashlib=hashlib,zipfile=zipfile,json=json,Path=Path)
            exec(compile(ast.Module(functions,type_ignores=[]),"notebook","exec"),ns)
            ns.update(cache=cache,dataset=tmp/"data",out=tmp/"run",checkpoint=tmp/"run/export/best.pt",
                      ROOT=tmp,NAME="training.zip",shutil=__import__("shutil"),
                      files=SimpleNamespace(upload=lambda:{"upload":PACKAGE.read_bytes()}))
            ns["prepare"]()
            self.assertEqual(sha(cache),sha(PACKAGE))
            ns["files"] = None
            ns["prepare"]()  # repeat without a new upload
            ds = ns["dataset"]
            subprocess.run([sys.executable,"-B",str(ds/"demo_train.py"),str(ds),"--check-only"],
                           cwd=ds,check=True)
            self.assertEqual(sha(ds/"manifest.json"),sha(DATASET/"manifest.json"))
            self.assertEqual(stats(validate(ds)),{
                "train":{"images":139,"negatives":15,"boxes":279,"groups":13},
                "val":{"images":12,"negatives":4,"boxes":12,"groups":6}})
            next((ds/"labels/train").glob("*.txt")).write_bytes(b"broken")
            with self.assertRaises(ValueError):
                validate(ds)
            ns["EXPECTED"] = "wrong"
            with self.assertRaises(ValueError):
                ns["unpack"](cache,ds)

    def test_drive_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            drive = root/"drive"
            run = root/"fresh"
            snapshots = Snapshots(drive,"A")
            self.assertIsNone(snapshots.restore(run))
            trainer = SimpleNamespace(last=root/"last.pt",best=root/"best.pt",csv=root/"results.csv",
                                      epochs=70,stop=False)
            for i in range(3):
                trainer.epoch=i
                for p in (trainer.last,trainer.best,trainer.csv):
                    p.write_bytes(f"fixture-{i}".encode())
                snapshots.save(trainer)
            self.assertEqual(Snapshots(drive,"A").restore(run)["epoch"],3)
            self.assertEqual((run/"weights/last.pt").read_bytes(),b"fixture-2")
            (drive/"snapshot-0/last.pt").write_bytes(b"incomplete")
            retry = Snapshots(drive,"A")
            self.assertEqual(retry.restore(run)["epoch"],2)
            self.assertEqual((run/"weights/best.pt").read_bytes(),b"fixture-1")
            self.assertEqual((run/"results.csv").read_bytes(),b"fixture-1")
            trainer.stop = True
            retry.save(trainer)
            self.assertTrue(Snapshots(drive,"A").restore(run)["done"])
            with self.assertRaises(RuntimeError):
                Snapshots(drive,"B").restore(run)

    def test_matches(self):
        boxes = [("sack",10,20,34,42),("sack",24,26,60,52)]
        preds = [[10,20,34,42,.99,5],[10,20,34,42,.45,1],[25,26,60,51,.18,0]]
        self.assertEqual(match(boxes,preds,.1),({0,1},1))
        self.assertEqual(match(boxes,preds,.25),({0},1))
        self.assertEqual(match([],preds,.25),(set(),2))

    def test_ultralytics_config_and_data(self):
        os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false")
        from ultralytics.cfg import get_cfg
        from ultralytics.data.utils import check_det_dataset
        for gib,batch in [(7,2),(12,4),(20,8)]:
            args = get_cfg(overrides=config(Path("work"),gib))
            self.assertEqual((args.batch,args.imgsz,args.patience),(batch,960,14))
        data = check_det_dataset(str(DATASET/"data.yaml"),autodownload=False)
        self.assertEqual(data["names"],{0:"garbage"})
        self.assertEqual(Path(data["val"]).resolve(),DATASET/"images/val")


if __name__=="__main__":
    unittest.main()

