"""Replay the six demos with a read-only copy of actual saved geometry."""
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

from . import evidence_stage2


def main(out):
    snapshot = Path("config/zones_config.json").read_bytes()
    def local(root):
        cfg = root/"config/zones_config.json"
        assert cfg.read_bytes()==snapshot
        zones = json.loads(snapshot)
        ids = {c["camera_id"] for c in json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]}
        zones["cameras"] = {cid:zones["cameras"][cid] for cid in ids}
        cfg.write_text(json.dumps(zones))
    with patch.object(evidence_stage2,"install",local):
        evidence_stage2.benchmark(out,1)
    assert Path("config/zones_config.json").read_bytes()==snapshot
    (out/"zone_sha256.txt").write_text(hashlib.sha256(snapshot).hexdigest())


if __name__=="__main__":
    main(Path(sys.argv[1]))

