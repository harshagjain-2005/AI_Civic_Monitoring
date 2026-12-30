"""Read-only geometry inventory. Never persist a candidate boundary."""
import json
from pathlib import Path
import sqlite3

import cv2
import numpy as np
import yaml

from backend import zones


def examine(points, w, h):
    try:
        zones.validate_polygon(points)
    except ValueError as exc:
        issue = str(exc)
    else:
        return {"valid": True}
    info = {"valid": False, "issue": issue}
    if issue != "Polygon edges cannot cross or touch.":
        return info
    edges = list(zip(points, points[1:] + points[:1]))
    pairs = [(i,j) for i,(a,b) in enumerate(edges) for j in range(i+2,len(edges))
             if (i or j != len(edges)-1) and zones.intersects(a,b,*edges[j])]
    info["crossing_edges_one_based"] = [[i+1,j+1] for i,j in pairs]
    if len(pairs) != 1 or w*h > 16_000_000:
        return info
    i,j = pairs[0]
    trial = points[:i+1] + points[i+1:j+1][::-1] + points[j+1:]
    try:
        zones.validate_polygon(trial)
    except ValueError:
        return info
    def mask(ring):
        vertices = np.rint(np.asarray(ring)*(w,h)).astype(np.int32)
        return cv2.fillPoly(np.zeros((h,w), np.uint8), [vertices], 1).astype(bool)
    before, after = mask(points), mask(trial)
    info["preview"] = dict(size=[w,h], before=int(before.sum()), after=int(after.sum()),
                           added=int((after & ~before).sum()), removed=int((before & ~after).sum()),
                           iou=float((before & after).sum()/(before | after).sum()))
    return info


def main():
    data = json.loads(Path("config/zones_config.json").read_text(encoding="utf8"))
    saved = dict(data["cameras"], default=data["default"])
    yaml_policies = yaml.safe_load(Path("config/garbage_monitoring.yaml").read_text())["cameras"]
    stored = {}
    db = Path("logs/disposal.sqlite3")
    if db.exists():
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True) as conn:
            stored = {k:json.loads(v) for k,v in conn.execute("SELECT camera,data FROM policies")}
        conn.close()
    results, defaults, duplicates = [], [], []
    for name, source in (("yaml",yaml_policies), ("sqlite",stored)):
        for cid, policy in source.items():
            for kind, rings in policy.items():
                defaults.extend(dict(source=name,camera=cid,type=kind,**examine(p,1280,720)) for p in rings)
    policies = {**yaml_policies, **stored}
    for cid in set(policies) - {"direct"}:
        saved.setdefault(cid, {})
    for cid, record in sorted(saved.items()):
        if "zones" not in record:
            for key in zones.LEGACY:
                raw = record.get("normalized",{}).get(key) or record.get(key,[])
                if any(a == b for a,b in zip(raw,raw[1:])):
                    duplicates.append([cid,key])
        doc = zones.migrate(cid, record, policies.get("direct" if cid=="default" else cid,{}), "")
        w,h = zones.dimensions(doc["reference_width"],doc["reference_height"])
        for row in doc["zones"]:
            results.append(dict(camera=cid,type=row["type"],enabled=row["enabled"],
                                **examine(row["points"],w,h)))
    print(json.dumps(dict(sources=len(saved), effective=results, fallback=defaults,
                          normalized_adjacent_duplicates=duplicates),indent=2))


if __name__ == "__main__":
    main()
