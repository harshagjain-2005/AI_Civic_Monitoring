"""Deterministic demo polygons in an isolated test configuration only."""
import json
from pathlib import Path

from backend import zones


def install(root, crossing=False):
    target = root / "config/zones_config.json"
    if target.resolve() == Path("config/zones_config.json").resolve():
        raise ValueError("Use an isolated test folder")
    rows = json.loads(Path("videos/demo_videos/manifest.json").read_text())["clips"]
    cams = {}
    for row in rows:
        cid, roi = row["camera_id"], row["roi"]
        if "monitored_zones" in roi:
            doc = zones.migrate(cid, {}, roi, "fixture")
            doc.update(reference_width=row["final"]["width"], reference_height=row["final"]["height"])
            cams[cid] = zones.persisted(doc)
        else:
            cams[cid] = roi
    if crossing:
        # Original Wirosaban outline on a file source for offline editor testing.
        cams[rows[-1]["camera_id"]] = dict(reference_width=480, reference_height=270,
            trespass_zone=[[20,135],[70,113],[75,124],[109,112],[128,132],[30,167],[32,171],[40,170]])
    target.write_text(json.dumps(dict(version=3, cameras=cams)), encoding="utf8")
