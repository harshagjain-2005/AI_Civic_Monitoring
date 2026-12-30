"""Offline integration smoke test with the two trained checkpoints on exposed data."""
import json
import os
from pathlib import Path
import tempfile
from evaluation.garbage.iwdd_dev import load_dev, ROOT
from evaluation.garbage.replay import isolate, replay
from backend import actor_profiles as profiles

if __name__=="__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        isolate(Path(tmp),"review")
        os.environ.update(CIVICGUARD_GARBAGE_PROFILE="advanced_group",CIVICGUARD_GARBAGE_DEVICE="0",
            CIVICGUARD_ACTOR_PROFILE="yolo26s",CIVICGUARD_WASTE_PROFILE="litter26n",CIVICGUARD_EVALUATION="1")
        from backend import dashboard as dp
        g,c,err=dp._create_isolated_model_pair()
        assert not err and profiles.info(c)["active"]=="yolo26s" and profiles.waste_info(g)["active"]=="litter26n"
        assert profiles.info(c)==profiles.info(dp.coco_model)
        assert profiles.waste_info(g)==profiles.waste_info(dp.garbage_model)
        row=load_dev()[0]
        path=ROOT/row["path"]
        data=json.loads((ROOT/"audit"/(path.stem+".json")).read_bytes())
        run=replay(dp,path,stride=max(1,round(data["fps"]/5)),cid=path.stem)
        assert run["health"]["action_sha256"]==dp.disposal.cfg["group_sha256"]
        assert not run["health"].get("failures") and run["health"]["action_windows"]
        dp.incidents.drain(120)
        dp.camera_manager.stop_all()
        out=dict(frames=run["frames"],actor=profiles.info(c),waste=profiles.waste_info(g),
            windows=run["health"]["action_windows"],action=run["health"]["action_sha256"])
        Path("outputs/advanced/trial.json").write_text(json.dumps(out,indent=1))
        print(out)
