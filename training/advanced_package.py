"""Generate two content-pinned Colab notebooks and allowlisted archives. Never uploads."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

BASE=Path("outputs/advanced")
DEST=BASE/"packages"
NOTEBOOKS=Path("training/notebooks")
SCRIPTS={
    "boxes":["training/__init__.py","training/advanced_detector.py"],
    "temporal":["training/__init__.py","training/advanced_fit.py","training/iwdd_train.py",
                "training/iwdd_features.py","garbage_monitoring/__init__.py",
                "garbage_monitoring/action_model.py","garbage_monitoring/video_features.py"]
}


def sha(p):
    with p.open("rb") as handle:
        return hashlib.file_digest(handle,"sha256").hexdigest()


def inputs(kind):
    root=BASE/kind
    names=["manifest.json"]
    if kind=="boxes":
        names+=["ATTRIBUTION.txt","yolo26n.pt"]
        for split in ("train","val"):
            for image in sorted((root/"images"/split).glob("*.jpg")):
                if len(image.stem)!=64 or not all(c in "0123456789abcdef" for c in image.stem):
                    raise ValueError("Unexpected input name")
                names.extend([f"images/{split}/{image.name}",f"labels/{split}/{image.stem}.txt"])
    else:
        names+=["projection.pt"]
        names+=[f.name for f in sorted(root.glob("vid[0-9][0-9][0-9][0-9].npz"))]
    for name in SCRIPTS[kind]:
        yield name,Path(name)
    for name in names:
        yield "dataset/"+name,root/name


def package(kind):
    obj=kind=="boxes"
    path=DEST/("CivicGuard_Objects.zip" if obj else "CivicGuard_Temporal.zip")
    temp=path.with_suffix(".tmp")
    with ZipFile(temp,"w") as z:
        for name,source in inputs(kind):
            if source.is_symlink() or not source.resolve().is_relative_to(Path.cwd().resolve()):
                raise ValueError("Input outside workspace")
            info=ZipInfo(name)
            info.compress_type=ZIP_DEFLATED
            z.writestr(info,source.read_bytes())
    with tempfile.TemporaryDirectory() as td, ZipFile(temp) as z:
        assert not z.testzip()
        assert len(z.namelist())==(2261 if obj else 385)
        z.extractall(td)
        command=("from training.advanced_detector import validate; print(validate(p)['counts'])" if obj else
                 "from training.advanced_fit import corpus; print({k:len(v) for k,v in corpus(p).items()})")
        subprocess.run([sys.executable,"-B","-c","from pathlib import Path; p=Path('dataset'); "+command],
                       cwd=td,check=True)
        module="training.advanced_detector" if obj else "training.advanced_fit"
        subprocess.run([sys.executable,"-B","-m",module,"--help"],cwd=td,stdout=subprocess.DEVNULL,check=True)
    temp.replace(path)
    return path


def notebook(kind,archive):
    obj=kind=="boxes"
    cells=[]
    def add(source,code=True):
        source=source.strip()+"\n"
        cell=dict(cell_type="code" if code else "markdown",metadata={},source=source.splitlines(True),
                  id=f"{kind}-{len(cells):02}")
        if code:
            ast.parse(source)
            cell.update(execution_count=None,outputs=[])
        cells.append(cell)
    title="Waste object transfer learning" if obj else "First disposal onset recognition"
    description=("Fine-tune the bundled COCO YOLO26n on 936 cleaned images. Evaluate 192 held-out images. "
        "Images come from the local Roboflow litter v1 export under CC BY 4.0 according to its README. "
        "The publisher's credits are in dataset/ATTRIBUTION.txt. Check Ultralytics licensing before use. "
        "This measures object localization only." if obj else
        "Train a causal context head on global and local MC3-18 features with a Kinetics initialization. "
        "The encoder stays frozen. The 316 training and 60 validation clips are represented by features, "
        "without source frames. Review MIVIA permission for cloud processing of derived features first. "
        "Each positive has one weak first-onset timestamp. This is a research ablation with lower local recall than Stage 3.")
    add(f"""# CivicGuard · {title}

{description}

Open **Runtime → Change runtime type** and choose an available free GPU. Click **Run all**. At the file prompt select only **{archive.name}** from the matching local build. No project checkout, evidence, private recordings or API keys are needed. The notebook checks the archive before executing any bundled code.

For recovery across a runtime reset, choose Drive below **before starting** and approve the mount. Only use your own trusted Drive folder. Default storage lasts for the current runtime. Rerunning resumes the last saved epoch, or restores a completed run. Choose a new run name to start over. A reset before the first saved epoch needs a new name. Download the results ZIP before leaving.""",False)
    deps='["ultralytics==8.4.177","pyyaml","matplotlib"]' if obj else '["numpy","matplotlib","opencv-python-headless"]'
    add('''import os, sys, json, hashlib, shutil, subprocess, zipfile, tempfile
from pathlib import Path
from google.colab import files
SAVE_TO_DRIVE = False
RUN_NAME = "trial-01"
if sys.version_info < (3,11):
    raise RuntimeError("Select a current Python 3.11+ Colab runtime")
if not RUN_NAME or not RUN_NAME.replace("-", "").isalnum():
    raise ValueError("Use letters, digits or hyphens")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", *'''+deps+'''], check=True)
import torch, torchvision
if not torch.cuda.is_available():
    raise RuntimeError("Select GPU under Runtime → Change runtime type, then run all again")
print("Python",sys.version.split()[0],"torch",torch.__version__,"torchvision",torchvision.__version__)
print(torch.cuda.get_device_name(), "CUDA", torch.version.cuda, "free GiB", round(torch.cuda.mem_get_info()[0]/2**30,2))
print("GPU check",torch.ones(1,device="cuda").item())
os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", CUBLAS_WORKSPACE_CONFIG=":4096:8")
''')
    add("## Load and validate the signed-off local dataset\n\nEach image and label pair or feature sequence is checked before training. Stop on a mismatch and use the notebook that was generated with that archive.",False)
    add(f'''KIND = "{kind}"
EXPECTED = "{sha(archive)}"
ROOT = Path("/content")/("civicguard-"+KIND+"-"+EXPECTED[:12])
ROOT.mkdir(exist_ok=True)
print("Choose {archive.name}")
uploaded = files.upload()
if len(uploaded)!=1:
    raise ValueError("Choose a single training package")
payload = next(iter(uploaded.values()))
if hashlib.sha256(payload).hexdigest()!=EXPECTED:
    raise ValueError("Wrong package or damaged download")
from io import BytesIO
with zipfile.ZipFile(BytesIO(payload)) as z:
    if z.testzip() or any(not (ROOT/f).resolve().is_relative_to(ROOT.resolve()) for f in z.namelist()):
        raise ValueError("Invalid archive")
    z.extractall(ROOT)
del uploaded,payload
dataset = ROOT/"dataset"
source = json.loads((dataset/"manifest.json").read_text())
print(json.dumps(source["summary"],indent=2))
prefix = Path("/content")
if SAVE_TO_DRIVE:
    from google.colab import drive
    drive.mount("/content/drive")
    prefix = Path("/content/drive/MyDrive")
out = prefix/"CivicGuard"/KIND/EXPECTED[:12]/RUN_NAME
out.parent.mkdir(parents=True,exist_ok=True)
'''+('''verify = "from training.advanced_detector import validate; print(validate(p)['counts'])"''' if obj else
      '''verify = "from training.advanced_fit import corpus; print({k:len(v) for k,v in corpus(p).items()})"''')+'''
subprocess.run([sys.executable,"-B","-c","from pathlib import Path; p=Path('dataset'); "+verify],cwd=ROOT,check=True)''')
    desc=("Use the bundled COCO initialization, 640-pixel images, 35 epochs maximum, AdamW, cosine schedule, AMP and 7-epoch patience. Ultralytics selects best.pt on validation fitness. The batch adapts to free GPU memory. Last.pt keeps interruption state until the run finishes." if obj else
        "The trainer loads the pretrained 400-class Kinetics projection, learns feature normalization from training groups and fits a context classifier plus time-offset regressor. Use 32 epochs maximum, mixed precision, group sampling, random view mixing, feature dropout and 7-epoch patience. Selection favors at most two negative alerts and then event F1. One-to-one matching uses a two-second release tolerance.")
    add("## Transfer learning and validation\n\n"+desc,False)
    module="training.advanced_detector" if obj else "training.advanced_fit"
    last="fit/weights/last.pt" if obj else "resume.pt"
    weight="best.pt" if obj else "iwdd_advanced.pt"
    add(f'''args=[sys.executable,"-B","-u","-m","{module}",str(dataset),str(out)]
last = out/"{last}"
if last.is_file():
    args.append("--resume")
elif out.exists():
    raise RuntimeError("No complete first epoch in this folder. Pick a new RUN_NAME")
print(" ".join(args))
subprocess.run(args,cwd=ROOT,check=True)
export=out/"export"
checkpoint=export/"{weight}"
''')
    add("## Verify the selected checkpoint and inspect precision and recall",False)
    add('''import matplotlib.pyplot as plt
''' + ('''report=json.loads((export/"results.json").read_text())
print("Best mAP epoch",report["best_map_epoch"],report["validation"])
expected=report["checkpoint_sha256"]
curves=json.loads((export/"curves.json").read_text())
pr=next(c for c in curves if "precision" in c["ylabel"].lower() and "recall" in c["xlabel"].lower())
for line in pr["y"]:
    plt.plot(pr["x"],line,alpha=.65)
plt.title("Box precision and recall by represented class")
''' if obj else '''report=json.loads((export/"result.json").read_text())
print(report["best"])
expected=report["sha256"]
history=json.loads((export/"history.json").read_text())
grid=history[report["best"]["epoch"]-1]["pr_grid"]
plt.scatter([r["recall"] for r in grid],[r["precision"] or 0 for r in grid],c=[r["threshold"] for r in grid])
plt.colorbar(label="Trigger threshold")
plt.title("Validation events at each tested threshold")
''')+'''with checkpoint.open("rb") as f:
    if hashlib.file_digest(f,"sha256").hexdigest()!=expected:
        raise ValueError("Checkpoint verification failed")
plt.xlabel("Recall")
plt.ylabel("Precision")
plt.xlim(0,1.02)
plt.ylim(0,1.02)
plt.grid(alpha=.25)
plt.savefig(export/"precision_recall.png",bbox_inches="tight")
plt.show()
print(checkpoint.name,expected)
(export/"environment.txt").write_text(subprocess.check_output([sys.executable,"-m","pip","list","--format=freeze"],text=True))
''')
    add('''shutil.copyfile(dataset/"manifest.json",export/"manifest.json")
if (dataset/"ATTRIBUTION.txt").exists():
    shutil.copyfile(dataset/"ATTRIBUTION.txt",export/"ATTRIBUTION.txt")
archive=shutil.make_archive("/content/CivicGuard_"+KIND+"_results","zip",export)
print("Download the results. Keep the original local models until independently evaluated.",archive)
files.download(archive)''')
    name="CivicGuard_Custom_Training" if obj else "CivicGuard_Temporal_Training"
    note=NOTEBOOKS/(name+".ipynb")
    doc=dict(cells=cells,metadata=dict(accelerator="GPU",kernelspec=dict(name="python3",display_name="Python 3"),
             language_info=dict(name="python")),nbformat=4,nbformat_minor=5)
    note.write_text(json.dumps(doc,indent=1,ensure_ascii=False)+"\n",encoding="utf8")
    return note


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    NOTEBOOKS.mkdir(parents=True,exist_ok=True)
    index={}
    for kind in SCRIPTS:
        path=package(kind)
        note=notebook(kind,path)
        index[kind]=dict(zip=path.name,sha256=sha(path),bytes=path.stat().st_size,
                         notebook=note.as_posix(),notebook_sha256=sha(note))
        print(index[kind],flush=True)
    (DEST/"index.json").write_text(json.dumps(index,indent=1))
