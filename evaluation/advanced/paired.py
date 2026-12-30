"""Fixed paired replay, single use per profile. Keep the original pilot tree read-only."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from backend import actor_profiles
from evaluation import stage3_independent as pilot, stage3_score, stage3_media
from evaluation.garbage.replay import isolate
from .catalog import OUT, read, digest, hashes


def setup(profile,out):
    lock=read(OUT/"lock.json")
    assert profile in lock["profiles"] and out.resolve()==(OUT/profile).resolve()
    assert hashes()==lock["hashes"],"Locked implementation changed"
    cases=lock["cases"]
    assert all(digest(Path(r["path"]))==r["sha256"] for r in cases)
    pilot.OUT=stage3_score.OUT=out
    # Inject the selected actor only after clearing all inherited deployment settings.
    def configure(root,mode):
        isolate(root,mode)
        os.environ["CIVICGUARD_ACTOR_PROFILE"]=profile
    pilot.isolate=configure
    try:
        dp,root=pilot.sandbox(cases)
    finally:
        pilot.isolate=isolate
    assert actor_profiles.info(dp.coco_model)["active"]==profile
    assert actor_profiles.waste_info(dp.garbage_model)["active"]=="original"
    assert dp.PARKING_JITTER and dp.disposal.mode=="review"
    return dp,root,cases


def execute(cmd,profile):
    import torch
    out=OUT/profile
    source=OUT/"lock.json"
    if cmd=="run":
        out.mkdir(exist_ok=False)
        (out/"lock.json").write_bytes(source.read_bytes())
    assert digest(out/"lock.json")==digest(source)
    dp,_,cases=setup(profile,out)
    try:
        if cmd=="run":
            with (out/"started").open("x") as f:
                print(digest(source),datetime.now(timezone.utc).isoformat(),file=f)
            memory={}
            for case in cases:
                torch.cuda.reset_peak_memory_stats()
                # The original runner selects elapsed PTS with its 'street' switch.
                # Only its clock changes. The lock and all reporting retain the source family.
                record=dict(case,family="street") if case["clock"]=="pts" else case
                pilot.process(dp,record)
                memory[case["cid"]]=dict(allocated_mib=torch.cuda.max_memory_allocated()/2**20,
                                         reserved_mib=torch.cuda.max_memory_reserved()/2**20)
                (out/"memory.json").write_text(json.dumps(memory,indent=1))
            dp.incidents.drain(120)
        elif cmd=="score":
            assert (out/"started").read_text().split()[0]==digest(source)
            predictions=stage3_score.inspect(dp,cases)
            result=stage3_score.score(cases,predictions)
            memory=read(out/"memory.json")
            reports=stage3_media.inspect(out)
            assert len(predictions)==len(reports)
            for category,m in result["metrics"].items():
                ids={r["cid"] for r in result["rows"] if r["category"]==category or
                     category=="garbage_"+r["family"] and r["category"]=="garbage"}
                m["peak_mib"]=max(memory[c]["allocated_mib"] for c in ids)
                m["groups"]=sorted({c["group"] for c in cases if c["cid"] in ids},key=str)
                print(category,m["tp"],m["fp"],m["fn"],round(m["calls_per_s"],2))
            result["source_audit"]=reports
            result["runs"]={c["cid"]:read(out/(c["cid"]+".json")) for c in cases}
            with (out/"scores.json").open("x") as f:
                json.dump(result,f,indent=1,allow_nan=False)
        else:
            raise ValueError("Use run or score")
    finally:
        dp.camera_manager.stop_all()


if __name__=="__main__":
    execute(*sys.argv[1:])
