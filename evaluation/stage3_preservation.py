"""Read-only reconciliation of the private local snapshot and current files."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import zipfile

ROOT = Path("outputs/stage3/checkpoint")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def main():
    original = json.loads((ROOT/"protected.json").read_bytes())
    changes = [k for k,v in original.items() if not Path(k).is_file() or digest(Path(k))!=v]
    src = json.loads((ROOT/"source.json").read_bytes())
    modified = [k for k,v in src.items() if not Path(k).is_file() or digest(Path(k))!=v]
    with zipfile.ZipFile(ROOT/"source.zip") as z:
        assert z.testzip() is None
        for k in z.namelist():
            assert hashlib.sha256(z.read(k)).hexdigest()==src[k]
        before = json.loads(z.read("config/zones_config.json"))
    after = json.loads(Path("config/zones_config.json").read_bytes())
    zone_changes = [k for k in set(before["cameras"])|set(after["cameras"])
                    if before["cameras"].get(k)!=after["cameras"].get(k)]
    with zipfile.ZipFile(ROOT/"history.zip") as z:
        assert z.testzip() is None
        old = json.loads(z.read("logs/violation_history.json"))
        current = json.loads(Path("logs/violation_history.json").read_bytes())
        retained = sum(row in current for row in old)
        prefix = Path("logs/alerts.txt").read_bytes().startswith(z.read("logs/alerts.txt"))
    live = Path("logs/incidents.sqlite3")
    with sqlite3.connect(live.resolve().as_uri()+"?mode=ro",uri=True) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        records = dict(db.execute("SELECT scope,count(*) FROM incidents GROUP BY scope"))
    db.close()
    stats = dict(count=len(original),by_root=Counter(k.split("/")[0] for k in original),
                 differing=changes,prior_source_entries=len(src),source_diff=modified,
                 changed_zone_sources=zone_changes,history_before=len(old),history_after=len(current),
                 retained=retained,alerts_prefix=prefix,live_integrity=integrity,live_scope=records,
                 initial_sha256={k:digest(ROOT/k) for k in ["source.zip","history.zip","disposal.sqlite3"]})
    print(json.dumps(stats,indent=2))
    assert retained==len(old) and prefix and integrity=="ok"
    assert not any(k.startswith(("datasets/","models/","outputs/","evidence/","runs/","videos/")) for k in changes)
    (ROOT/"reconciled.json").write_text(json.dumps(stats,indent=2))


if __name__=="__main__":
    main()

