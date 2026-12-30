"""Install a local trained action head and report its digest for configuration."""
import argparse
import json
from pathlib import Path
import shutil

import torch

from garbage_monitoring.action_model import ActionHead, Trigger
from garbage_monitoring.video_features import MODELS, VERSION, HASHES, digest


def install(run):
    info = json.loads((run/"selection.json").read_text())["selected"]
    if info["name"] not in HASHES or info["variant"] not in ("appearance","motion","context"):
        raise ValueError("Unknown architecture")
    src = run/(info["name"]+"_"+info["variant"]+".pt")
    sha = digest(src)
    if sha!=info["sha256"] or src.stat().st_size>8*1024**2:
        raise ValueError("Changed training checkpoint")
    data = torch.load(src,map_location="cpu",weights_only=True)
    if (data["version"]!=VERSION or data["name"]!=info["name"] or data["variant"]!=info["variant"]
            or data["threshold"]!=info["threshold"] or data["sha256"]!=HASHES[data["name"]]):
        raise ValueError("Inconsistent selection")
    Trigger(data["threshold"])
    ActionHead(data["variant"]).load_state_dict(data["state"],strict=True)
    dst = MODELS/"iwdd_action.pt"
    if dst.exists() and digest(dst)!=sha:
        raise FileExistsError("Keep the previous local export separately before installing another")
    tmp = dst.with_suffix(".tmp")
    shutil.copyfile(src,tmp)
    if digest(tmp)!=sha:
        raise ValueError("Export failed")
    tmp.replace(dst)
    print("Installed",dst)
    print("action_sha256:",sha)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run",type=Path)
    install(p.parse_args().run)
