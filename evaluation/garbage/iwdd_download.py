"""Resume the official public benchmark without credentials, uploads or training."""
import argparse
import concurrent.futures as cf
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time

import requests

ROOT = Path("datasets/MIVIA-IWDD-500")
FOLDERS = {
    "train": ("1odCPziWwOmjNAd0NCaXM1RmGXFbik7Oe","1W7hJtL9PXrNGqHoRaSKO4ED2P3Y4fhhs"),
    "test": ("12h0aPFrVnKOvNsGZ_aBhOXf7nIPrOfNq","1QlFQWKCQrnaox6GdKqPPQUZP6kbJOu7P"),
}
LOCAL = threading.local()


def session():
    if not hasattr(LOCAL, "client"):
        LOCAL.client = requests.Session()
    return LOCAL.client


def index(root):
    catalog = {}
    for split, folders in FOLDERS.items():
        for folder, kind, ext in zip(folders, ["labels","videos"], ["json","mp4"]):
            response = session().get("https://drive.google.com/embeddedfolderview",
                                     params={"id":folder},timeout=(15,60))
            response.raise_for_status()
            pairs = re.findall(r'/file/d/([\w-]+)/view[^<]*.*?class="flip-entry-title">(vid\d{4}\.(?:mp4|json))',
                               response.content.decode("utf8"))
            if len(pairs) != (400 if split=="train" else 100):
                raise ValueError(f"Unexpected Drive listing for {split}/{kind}")
            for uid,name in pairs:
                if name in catalog or not name.endswith("."+ext):
                    raise ValueError(name)
                catalog[name] = dict(split=split,kind=kind,uid=uid)
    for i in range(1,501):
        stem = f"vid{i:04}"
        if catalog[stem+".mp4"]["split"] != catalog[stem+".json"]["split"]:
            raise ValueError("Inconsistent official split")
    root.mkdir(exist_ok=True,parents=True)
    path = root/"official.json"
    if path.exists() and json.loads(path.read_text()) != catalog:
        raise ValueError("Published IDs changed. Inspect before continuing.")
    if not path.exists():
        path.write_text(json.dumps(catalog,indent=2,sort_keys=True))
    return catalog


def transfer(item):
    root,name,info = item
    path = root/info["split"]/info["kind"]/name
    path.parent.mkdir(exist_ok=True,parents=True)
    if path.is_file():
        return "existing"
    for attempt in range(3):
        if shutil.disk_usage(root).free < 5*2**30:
            raise OSError("Insufficient disk space")
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                tmp = Path(f.name)
            try:
                url = "https://drive.usercontent.google.com/download"
                with session().get(url,params={"id":info["uid"],"export":"download"},
                                   stream=True,timeout=(15,90)) as r, tmp.open("wb") as out:
                    r.raise_for_status()
                    if not r.url.startswith("https://") or "text/html" in r.headers.get("Content-Type",""):
                        raise ValueError("Expected a public file, received a landing page")
                    for chunk in r.iter_content(256*1024):
                        if out.tell()+len(chunk) > (256*2**20 if name.endswith(".mp4") else 65536):
                            raise ValueError("Unexpected payload size")
                        out.write(chunk)
                with tmp.open("rb") as inp:
                    if name.endswith(".mp4"):
                        if inp.read(8)[4:]!=b"ftyp":
                            raise ValueError("Not MP4")
                    elif not isinstance(json.load(inp),dict):
                        raise ValueError("Not a JSON object")
                tmp.rename(path)
                return "downloaded"
            finally:
                tmp.unlink(missing_ok=True)
        except requests.RequestException as err:
            status = err.response.status_code if err.response is not None else None
            if status in (401,403,404) or attempt==2:
                raise RuntimeError(f"HTTP {status} or network error") from err
            time.sleep(5*(attempt+1))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--split",choices=FOLDERS,default="train")
    p.add_argument("--jobs",type=int,default=4,choices=range(1,7))
    args=p.parse_args()
    catalog=index(args.root)
    tasks=[(args.root,name,info) for name,info in sorted(catalog.items())
           if info["split"]==args.split]
    failures={}
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        jobs={pool.submit(transfer,t):t[1] for t in tasks}
        for i,job in enumerate(cf.as_completed(jobs),1):
            try:
                job.result()
            except Exception as exc:
                failures[jobs[job]]=str(exc)
                print(jobs[job],exc,flush=True)
                if len(failures)>=15:
                    for pending in jobs:
                        pending.cancel()
                    raise RuntimeError("Repeated download failures. Check access before resuming.")
            if i%20==0:
                print(args.split,i,len(tasks),"failed",len(failures),flush=True)
    (args.root/(args.split+"-errors.json")).write_text(json.dumps(failures,indent=2))
    if failures:
        raise SystemExit(1)


if __name__=="__main__":
    main()
