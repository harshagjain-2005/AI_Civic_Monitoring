"""Trace high-rate parking ground points through the real camera rule."""
from pathlib import Path
import sys
import json

import cv2

from .evidence_stage2 import setup


def trace(out):
    dp, root = setup(out)
    log = []
    report = dp.log_nopark_debug
    def record(v, inside, entry, verified):
        log.append(dict(id=v["id"],point=v["ground_point"],bbox=v["bbox"],label=v["label"],
                        confidence=v["confidence"],inside=inside,verified=verified,
                        since=entry["stationary_since_ts"],ts=entry["last_seen_ts"]))
        return report(v,inside,entry,verified)
    dp.log_nopark_debug = record
    for row in json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]:
        if "no_parking_zone" not in row["roi"]:
            continue
        log.clear()
        cid = row["camera_id"]
        g,c,error = dp._create_isolated_model_pair()
        assert not error,error
        ctx = dict(camera_id=cid, camera_name=row["name"], garbage_model=g, coco_model=c,
                   garbage_tracks={}, trespass_tracks={}, nopark_tracks={}, disposal_source="file",
                   disposal_file=row["local_path"])
        cap = cv2.VideoCapture(row["local_path"])
        i = 0
        while True:
            ok,frame = cap.read()
            if not ok:
                break
            ctx["disposal_frame_index"] = i
            dp.process_frame(frame,ctx,video_ts_sec=cap.get(cv2.CAP_PROP_POS_MSEC)/1000)
            i += 1
        cap.release()
        dp.incidents.finish(ctx)
        assert i==int(row["final"]["nb_frames"])
        (out/(cid+".json")).write_text(json.dumps(log))
        print(cid,[r["ts"] for r in log if r["verified"]],flush=True)
    dp.incidents.drain(120)
    dp.camera_manager.stop_all()


if __name__=="__main__":
    trace(Path(sys.argv[1]))

