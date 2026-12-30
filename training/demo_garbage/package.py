"""Adapt the original notebook and generate a single verifiable, private upload."""
import ast
import hashlib
import json
from pathlib import Path
import zipfile

from .build import ROOT, OUT, DATASET
from .demo_data import sha, validate

HERE = Path(__file__).parent
TEMPLATE = ROOT/"training/notebooks/CivicGuard_Custom_Training.ipynb"
NOTEBOOK = TEMPLATE.with_name("CivicGuard_Demo_Training.ipynb")
PACKAGE = OUT/"CivicGuard_Demo_Training.zip"

INTRO = """# CivicGuard · Garbage demonstration
**Private academic profile** · YOLO26n · 1 class · 960 pixels

Choose a GPU under **Runtime → Change runtime type**, then choose **Run all**. Authorize your Google Drive and select **CivicGuard_Demo_Training.zip** once. The last cell downloads **best.pt**.

Both demonstration videos are training material. Only separate auxiliary scenes are used for checkpoint selection. Keep this package private and confirm that you have permission for cloud processing and presentation. Only mount Drive in a notebook you trust.

This adapts the existing CivicGuard_Custom_Training workflow. It installs [Ultralytics 8.4.177](https://pypi.org/project/ultralytics/8.4.177/) and keeps Colab's GPU-enabled PyTorch.
"""

EXTRACT = '''from google.colab import drive
drive.mount("/content/drive")
HOME = Path("/content/drive/MyDrive/CivicGuard/GarbageDemo")
HOME.mkdir(parents=True, exist_ok=True)
NAME = "CivicGuard_Demo_Training.zip"
ROOT = Path("/content") / ("civicguard-demo-" + EXPECTED[:12])
ROOT.mkdir(exist_ok=True)
dataset = ROOT/"data"
out = HOME/RUN_NAME
export = out/"export"
checkpoint = export/"best.pt"
cache = HOME/("inputs-"+EXPECTED[:12])/NAME
cache.parent.mkdir(exist_ok=True)

def unpack(source, destination):
    with zipfile.ZipFile(source) as z:
        checks = z.read("SHA256SUMS.json")
        if hashlib.sha256(checks).hexdigest() != EXPECTED:
            raise ValueError("Choose the ZIP produced with this notebook.")
        wanted = json.loads(checks)
        entries = set(wanted) | {"SHA256SUMS.json", "CivicGuard_Demo_Training.ipynb"}
        if set(z.namelist()) != entries or len(z.namelist()) != len(entries):
            raise ValueError("Unexpected or missing archive entries")
        for name, digest in wanted.items():
            path = (destination/name).resolve()
            if not path.is_relative_to(destination.resolve()):
                raise ValueError("Invalid archive path")
            payload = z.read(name)
            if hashlib.sha256(payload).hexdigest() != digest:
                raise ValueError("Damaged file " + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)

def prepare():
    for source in (cache, Path("/content")/NAME, Path("/content/drive/MyDrive")/NAME):
        if not source.is_file():
            continue
        try:
            unpack(source, dataset)
        except (ValueError, KeyError, zipfile.BadZipFile, OSError) as exc:
            print("Skipping invalid input", source, exc)
            continue
        break
    else:
        print("Select the single CivicGuard_Demo_Training.zip file")
        uploaded = files.upload()
        if len(uploaded) != 1:
            raise ValueError("Select one ZIP file and run the cell again")
        source = ROOT/NAME
        source.write_bytes(next(iter(uploaded.values())))
        unpack(source, dataset)
    if source != cache:
        tmp = cache.with_suffix(".partial")
        shutil.copyfile(source,tmp)
        tmp.replace(cache)
    print("Your persistent run folder", out)
    print("Your selected checkpoint", checkpoint)

prepare()
command = [sys.executable, "-B", "-u", str(dataset/"demo_train.py"), str(dataset)]
subprocess.run(command + ["--check-only"], check=True, cwd=dataset)
print(json.loads((dataset/"manifest.json").read_bytes())["summary"])
'''

FIT = """## Fine-tune and select a checkpoint

The [COCO-pretrained YOLO26n](https://docs.ultralytics.com/models/yolo26/) checkpoint is inside the ZIP. Training uses AdamW, a cosine schedule, AMP, a GPU-dependent batch of 2–8, restrained scale and color changes, and light mosaic augmentation. Maximum 70 epochs with patience 14. The small validation set contains other scenes, mostly bags.

Two rotating Drive snapshots preserve the last and best weights, optimizer state and metrics. After a disconnect, **Run all** again with the same RUN_NAME. It restores the newest intact completed epoch. If no epoch finished, it starts again. A completed run repeats export and validation without fitting again. Choose a new run name only to begin another trial.

[Training and resume documentation](https://docs.ultralytics.com/modes/train/) · [Colab runtime and Drive FAQ](https://research.google.com/colaboratory/faq.html)
"""

DIAGNOSTIC = '''from IPython.display import display
from PIL import Image, ImageDraw
before = json.loads((dataset/"baseline.json").read_bytes())["960"]
after = json.loads((export/"demo_rehearsal.json").read_bytes())
print("TRAINING FRAMES ONLY · localization check at IoU 0.50")
for score in ("0.10","0.25"):
    for scene in ("sidewalk","kerb"):
        a,b = [r["confidence"][score][scene] for r in (before,after)]
        print(scene, "confidence",score, "default hits",a["hits"], "new hits",b["hits"],
              "out of",b["targets"], "new unmatched predictions", b["unmatched_predictions"])
        if score == "0.25":
            print(b["objects"])
print("Teal = annotation. Orange = new prediction at confidence 0.25 or higher.")
records = json.loads((dataset/"manifest.json").read_bytes())["records"]
examples = ("sidewalk_0165","sidewalk_0267","sidewalk_0341","kerb_0055","kerb_0072","kerb_0167")
for key in examples:
    r = next(r for r in records if r["id"] == key)
    im = Image.open(dataset/"images/train"/(key+".jpg")).convert("RGB")
    draw = ImageDraw.Draw(im)
    for _,x,y,right,bottom in r["boxes"]:
        draw.rectangle((x-2,y-2,right+2,bottom+2),outline="#32ffca",width=2)
    for x,y,right,bottom,conf,cls in after["raw_xyxy_conf_cls"][key]:
        if conf >= .25:
            draw.rectangle((x,y,right,bottom),outline="#ff9a26",width=2)
    print(key)
    im.thumbnail((980,560))
    display(im)
'''

DOWNLOAD = '''for name in ("manifest.json","ATTRIBUTION.txt","baseline.json"):
    shutil.copyfile(dataset/name, export/name)
print("Persistent copy", checkpoint)
print("Keep this SHA-256 for the separate local preview", expected)
# Re-run this cell to download your selected weights again.
files.download(str(checkpoint))
'''


def notebook(fingerprint):
    nb = json.loads(TEMPLATE.read_bytes())
    original = nb["cells"]
    setup = "".join(original[1]["source"])
    setup = setup.replace('SAVE_TO_DRIVE = False\nRUN_NAME = "trial-01"',
                          f'EXPECTED = "{fingerprint}"\nRUN_NAME = "demo-{fingerprint[:10]}"')
    if fingerprint not in setup:
        raise ValueError("Check original notebook setup cell")
    launch = """subprocess.run(command + [str(out)], check=True, cwd=dataset)
if not checkpoint.is_file():
    raise RuntimeError("Export incomplete. Reconnect to the same Drive and run all.")
print("Verified export exists", checkpoint)
"""
    plot = "".join(original[7]["source"]).replace("Box precision and recall by represented class",
                                                  "Validation · garbage boxes")
    content = [
        ("markdown", INTRO), ("code",setup),
        ("markdown","## Load verified training data\n\nThe first run caches the ZIP in your private Drive. Later runs reuse it. You may also put the ZIP at the top level of My Drive before running this notebook."),
        ("code", EXTRACT), ("markdown", FIT), ("code",launch),
        ("markdown","## Validation on separate auxiliary scenes\n\nUse these metrics for checkpoint selection. There are only 12 validation images across six scene groups."),
        ("code",plot),
        ("markdown","## Rehearsal on the two training clips\n\nCompare unaugmented full frames at 960 pixels. Review which items are localized during release and placement. These observations cannot measure independent accuracy or prove that a person discarded something."),
        ("code",DIAGNOSTIC),
        ("markdown","## Save your academic demo model\n\nThe browser downloads best.pt. If blocked, use the printed Drive location. Preserve all general monitoring weights. A separate local preview command is in README.md."),
        ("code",DOWNLOAD)]
    nb["cells"] = []
    for idx,(kind,text) in enumerate(content):
        cell = dict(cell_type=kind,metadata={},id=f"garbage-demo-{idx:02}",source=(text.strip()+"\n").splitlines(True))
        if kind == "code":
            ast.parse(text)
            cell.update(execution_count=None,outputs=[])
        nb["cells"].append(cell)
    nb["metadata"]["accelerator"] = "GPU"
    NOTEBOOK.write_bytes((json.dumps(nb,indent=1,ensure_ascii=False)+"\n").encode("utf-8"))


def package():
    rows = validate(DATASET)
    if json.loads((DATASET/"baseline.json").read_bytes())["input_sha256"] != sha(DATASET/"manifest.json"):
        raise ValueError("Baseline and annotation versions differ")
    html = (HERE/"review_template.html").read_text(encoding="utf-8")
    (DATASET/"review.html").write_bytes(html.replace("__ROWS__",json.dumps(rows).replace("<",r"\u003c")).encode())
    paths = {p.relative_to(DATASET).as_posix():p for p in DATASET.rglob("*")
             if p.is_file() and p.suffix in {".jpg",".txt",".json",".yaml",".pt",".html"}}
    for name in ("demo_data.py","demo_train.py","README.md"):
        paths[name] = HERE/name
    payload = json.dumps({k:sha(v) for k,v in sorted(paths.items())},sort_keys=True).encode()
    fingerprint = hashlib.sha256(payload).hexdigest()
    notebook(fingerprint)
    temp = PACKAGE.with_suffix(".partial")
    with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for name,p in sorted(paths.items()):
            z.write(p,name)
        z.write(NOTEBOOK,NOTEBOOK.name)
        z.writestr("SHA256SUMS.json",payload)
    with zipfile.ZipFile(temp) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(bad)
    temp.replace(PACKAGE)
    PACKAGE.with_suffix(".sha256").write_text(sha(PACKAGE)+"  "+PACKAGE.name+"\n")
    print(NOTEBOOK,PACKAGE,PACKAGE.stat().st_size,sha(PACKAGE),"demo-"+fingerprint[:10],sep="\n")


if __name__ == "__main__":
    package()

