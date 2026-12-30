"""Optional detector-only replay for the academic profile. No monitoring imports."""
import argparse
import datetime
import json
import os
from pathlib import Path

import cv2

from .demo_data import sha

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT/"outputs/garbage_demo"


def render(model, source, dest, device, conf):
    reader = cv2.VideoCapture(str(source))
    fps = reader.get(cv2.CAP_PROP_FPS)
    size = tuple(round(reader.get(i)) for i in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT))
    frames = round(reader.get(cv2.CAP_PROP_FRAME_COUNT))
    if not reader.isOpened() or not fps or frames<=0:
        raise RuntimeError(f"Could not read {source}")
    writer = cv2.VideoWriter(str(dest),cv2.VideoWriter_fourcc(*"mp4v"),fps,size)
    frame_count = boxes = 0
    try:
        if not writer.isOpened():
            raise RuntimeError(f"Could not create {dest}")
        while True:
            ok,frame = reader.read()
            if not ok:
                break
            result = model.predict(frame,imgsz=960,device=device,conf=conf,verbose=False)[0]
            boxes += len(result.boxes)
            image = result.plot(line_width=2,font_size=13)
            cv2.putText(image,"Academic demo | Object detection", (18,size[1]-20),
                        cv2.FONT_HERSHEY_SIMPLEX,.75,(10,10,10),4,cv2.LINE_AA)
            cv2.putText(image,"Academic demo | Object detection", (18,size[1]-20),
                        cv2.FONT_HERSHEY_SIMPLEX,.75,(251,250,244),1,cv2.LINE_AA)
            writer.write(image)
            frame_count += 1
    finally:
        reader.release()
        writer.release()
    if frame_count != frames:
        raise RuntimeError(f"Incomplete decode for {source}")
    return dict(frames=frame_count,boxes=boxes,fps=fps,video=str(dest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights",type=Path,default=HOME/"trained/best.pt")
    parser.add_argument("--sha256",required=True,help="Digest printed by your own completed Colab run")
    parser.add_argument("--confidence",type=float,default=.25)
    args = parser.parse_args()
    if not 0 < args.confidence <= 1:
        parser.error("Confidence must be in (0,1]")
    if not args.weights.is_file() or sha(args.weights) != args.sha256.lower():
        parser.error("Provide the trusted demo checkpoint and its matching SHA-256")
    os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false")
    import torch
    from ultralytics import YOLO
    detector = YOLO(str(args.weights))
    if detector.task != "detect" or detector.names != {0:"garbage"}:
        parser.error("Expected the dedicated single-class garbage model")
    device = 0 if torch.cuda.is_available() else "cpu"
    folder = HOME/"previews"/datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    clips = json.loads((ROOT/"videos/demo_videos/manifest.json").read_bytes())["clips"]
    report = dict(profile="academic-garbage-demo-v1",sha256=args.sha256,confidence=args.confidence,
                  imgsz=960,clips=[])
    for name in ("garbage_throwing_01.mp4","garbage_throwing_02.mp4"):
        clip = next(c for c in clips if c["file"]==name)
        source = ROOT/clip["local_path"]
        if sha(source) != clip["sha256"]:
            raise ValueError(f"Source changed {name}")
        report["clips"].append(render(detector,source,folder/name,device,args.confidence))
        print(folder/name)
    (folder/"report.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()

