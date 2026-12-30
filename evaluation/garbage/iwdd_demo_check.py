"""Supplemental known-positive development playback. Excluded from test metrics."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from .iwdd import verify
from .iwdd_dev import load_dev
from .iwdd_holdout import OUT
from .iwdd_download import ROOT
from .replay import isolate,replay


def main():
    p = argparse.ArgumentParser()
    p.add_argument("profile",choices=["hybrid","action"])
    profile = p.parse_args().profile
    out = OUT/("demo_"+profile)
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        isolate(Path(tmp),"review")
        os.environ.update(CIVICGUARD_GARBAGE_DEVICE="0",CIVICGUARD_GARBAGE_PROFILE=profile,
                          CIVICGUARD_LOGS_DIR=str(out.resolve()))
        from backend import dashboard as dp
        (out/"config.json").write_text(json.dumps(dp.disposal.cfg,indent=2))
        for x in load_dev():
            if x["id"] not in ([292] if profile=="hybrid" else [107,292,429]):
                continue
            path = ROOT/x["path"]
            meta = json.loads((ROOT/"audit"/(path.stem+".json")).read_text())
            result = replay(dp,path,stride=max(1,round(meta["fps"]/5)),cid=path.stem)
            result["playable"] = sum(verify(dp.disposal.storage(),e) for e in result["events"])
            if result["health"].get("action_error") or result["playable"]!=len(result["events"]):
                raise RuntimeError(path.stem)
            (out/(path.stem+".json")).write_text(json.dumps(result,indent=2))
            print(profile,path.stem,result["playable"])
        dp.camera_manager.stop_all()


if __name__=="__main__":
    main()
