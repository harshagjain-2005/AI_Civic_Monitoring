"""Compare anonymous release support on saved detector calls without rerunning YOLO."""
import argparse
from pathlib import Path
import json
import time
import cv2
import numpy as np

from garbage_monitoring.release import Release
from garbage_monitoring.video_features import digest


def replay(path, trace, expected):
    if digest(path) != expected:
        raise ValueError("Media changed")
    model = Release()
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    durations, events = [], []
    prev = -1
    try:
        for row in trace:
            index = round(row["t"]*fps)
            for _ in range(index-prev):
                if not cap.grab():
                    raise IOError(path)
            prev = index
            ok, frame = cap.retrieve()
            if not ok:
                raise IOError(path)
            start = time.perf_counter()
            event = model.step(row["t"], frame, row["actors"])
            durations.append(1000*(time.perf_counter()-start))
            if event and (not events or event["time"]-events[-1]["time"] >= 15):
                events.append(event)
    finally:
        cap.release()
    return dict(frames=len(trace), events=events, ms=np.percentile(durations, [50, 95]).tolist())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--sidewalk-only", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    diag = Path("outputs/stage3/diagnosis")
    rows = json.loads((diag/"cases.json").read_bytes())
    demo = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"][0]
    result = dict(sidewalk=replay(Path(demo["local_path"]),
                                  json.loads((diag/"observations.json").read_bytes()),demo["sha256"]))
    print(result)
    if not args.sidewalk_only:
        for k, row in rows.items():
            trace = json.loads(Path("outputs/stage1/integrated",k+".trace").read_bytes())
            path = Path("datasets/MIVIA-IWDD-500/train/videos",k+".mp4")
            result[k] = replay(path, trace, row["sha256"])
            if result[k]["events"]:
                print(k, row["onset"], result[k])
    with args.out.open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()

