"""Run the real dashboard_pro entry point, replacing only Flask's network bind."""
import json
from pathlib import Path
import os
import runpy
from unittest.mock import patch

from flask import Flask
from evaluation.garbage.replay import isolate


def setup(root):
    if root.parent != Path("outputs/ai_concurrency").resolve():
        raise ValueError("Use a fresh isolated evaluation directory")
    root.mkdir(parents=True, exist_ok=False)
    isolate(root, "review")
    del os.environ["CIVICGUARD_GARBAGE_MODE"]
    cfg = root/"config/cameras.json"
    registry = json.loads(cfg.read_bytes())
    clips = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
    cams = {c["id"]:c for c in registry["cameras"]}
    selected = [cams[c["camera_id"]] for c in clips]
    assert len(selected)==6 and all(c["is_demo_footage"] and c["source_type"]=="file" for c in selected)
    registry.update(cameras=selected,demo_streams=[])
    cfg.write_text(json.dumps(registry),encoding="utf8")
    with patch.object(Flask,"run",autospec=True) as bind:
        app = runpy.run_path("dashboard_pro.py",run_name="__main__")["dashboard"]
        assert bind.call_args.args[0] is app.app
    assert app.incidents.root.is_relative_to(root) and app.incidents.path.is_relative_to(root)
    assert app.garbage_model.names=={0:"garbage"}
    assert all(app.coco_model.names[k]==v for k,v in app.actor_profiles.LABELS.items())
    return app,root,clips
