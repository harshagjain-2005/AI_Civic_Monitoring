"""Development-only dwell sensitivity. Never open or re-score the pilot."""
from itertools import groupby
import json
from pathlib import Path
import sys

from .evidence_stage2 import setup


def run(dp, rows, dwell):
    state = {}
    events = []
    for ts, group in groupby(rows, key=lambda row: row["ts"]):
        seen = set()
        for r in group:
            seen.add(r["id"])
            emitted, entry = dp.update_zone_track(
                state, r["id"], r["inside"], r["confidence"], None,
                reference_point=r["point"], require_stationary=True,
                now_ts=ts, dwell_seconds=dwell, grace_seconds=3, bbox=r["bbox"])
            if emitted:
                events.append(dict(start=entry["stationary_since_ts"], decision=ts))
        dp.decay_missing_tracks(state, seen, ts, 3)
    return events


def queue(wait):
    # One synthetic vehicle stops, then leaves the monitored area.
    for tick in range((wait + 2)*10):
        t = tick/10
        yield dict(ts=t, id=1, inside=t <= wait, point=[200, 250],
                   confidence=.95, bbox=[120, 120, 280, 250])


def main(folder, out):
    cases = {p.stem: json.loads(p.read_bytes()) for p in folder.glob("cam_demo_no_parking_*.json")}
    assert len(cases) == 2
    cases.update({f"synthetic_wait_{wait}":list(queue(wait)) for wait in (4, 6, 12, 20)})
    dp, _ = setup(out)
    try:
        result = {}
        for jitter in (False, True):
            dp.PARKING_JITTER = jitter
            result[str(jitter)] = {dwell: {name:run(dp, rows, dwell) for name, rows in cases.items()}
                                   for dwell in (5, 10, 15)}
        (out/"result.json").write_text(json.dumps(result, indent=2))
        print(result)
    finally:
        dp.camera_manager.stop_all()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

