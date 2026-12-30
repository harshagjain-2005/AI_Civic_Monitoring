"""Only Stage 3 exposed views. Save detector arrays before any tracking or policy."""
import argparse
import json
import os
from pathlib import Path
import time
import cv2
import numpy as np
import torch

from garbage_monitoring.video_features import digest

OUT = Path("outputs/advanced")
OLD = Path("outputs/stage3/independent")
CONFIGS = {"yolov8n":640, "yolo26n":640, "yolo26s":640, "yolo11s":640,
           "v8large":960, "v8rotated":640, "rfnano":384}


def detector(name,street=False):
    if name == "rfnano":
        from transformers import AutoImageProcessor, AutoModelForObjectDetection
        folder = OUT/"rf"
        model = AutoModelForObjectDetection.from_pretrained(folder,local_files_only=True,
            trust_remote_code=False,use_safetensors=True).to("cuda").eval()
        pre = AutoImageProcessor.from_pretrained(folder,local_files_only=True,trust_remote_code=False)
        def detect(img):
            wh = torch.tensor([img.shape[:2]], device="cuda")
            batch = pre(images=cv2.cvtColor(img,cv2.COLOR_BGR2RGB),return_tensors="pt").to("cuda")
            result = pre.post_process_object_detection(model(**batch),target_sizes=wh,threshold=.10)[0]
            names = ["person","bicycle","car","motorcycle","airplane","bus","train","truck"]
            return [b+[s,names.index(model.config.id2label[l])] for b,s,l in
                    zip(result["boxes"].tolist(),result["scores"].tolist(),result["labels"].tolist())
                    if model.config.id2label[l] in names]
        return detect
    from ultralytics import YOLO
    path = Path("models/detectors/yolov8n.pt")
    if name.startswith(("yolo26","yolo11")):
        path = OUT/(name+".pt")
        entry, = [a for a in json.loads((OUT/"ultralytics.json").read_bytes())["assets"] if a["name"]==path.name]
        assert "sha256:"+digest(path)==entry["digest"]
    else:
        assert digest(path)==json.loads((OUT/"initial.json").read_bytes())[path.as_posix()]
    model = YOLO(path)
    def detect(img):
        if name=="v8rotated":
            img=cv2.rotate(img,cv2.ROTATE_90_CLOCKWISE)
        row = model.predict(img,conf=.10,imgsz=1280 if street else CONFIGS[name],device=0,verbose=False)[0]
        return row.boxes.data.cpu().tolist()
    return detect


@torch.inference_mode()
def run(name,street):
    stem = ("roads_" if street else "lobby_")+name
    dest = OUT/"actors"/(stem+".json")
    dest.parent.mkdir(parents=True,exist_ok=True)
    assert not dest.exists()
    model = detector(name,street)
    torch.cuda.reset_peak_memory_stats()
    rows = {}
    ms = []
    for case in json.loads((OLD/"lock.json").read_bytes())["cases"]:
        if case["family"]!=("street" if street else "caviar"):
            continue
        assert digest(Path(case["path"]))==case["sha256"]
        cap = cv2.VideoCapture(case["path"])
        step = max(1,round(case["fps"]/5))
        rec = rows[case["cid"]] = []
        for idx in range(case["frames"]):
            assert cap.grab()
            if not idx%step:
                ok,frame = cap.retrieve()
                assert ok
                if street and idx==0:
                    start=cap.get(cv2.CAP_PROP_POS_MSEC)/1000
                t=cap.get(cv2.CAP_PROP_POS_MSEC)/1000-start if street else idx/25
                begin=time.perf_counter()
                boxes=model(frame)
                ms.append((time.perf_counter()-begin)*1000)
                rec.append([idx,t,boxes])
        cap.release()
        print(stem,case["cid"],len(rec),flush=True)
    stats=dict(name=name, samples=len(ms), p50_p95_ms=np.percentile(ms[1:],[50,95]).tolist(),
               detector_fps=(len(ms)-1)*1000/sum(ms[1:]), peak_mib=torch.cuda.max_memory_allocated()/2**20)
    with dest.open("x") as f:
        json.dump(dict(stats=stats,rows=rows),f)
    print(stats,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("names",nargs="+",choices=CONFIGS)
    parser.add_argument("--street",action="store_true")
    args=parser.parse_args()
    os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false",YOLO_CONFIG_DIR=str(OUT.resolve()))
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    for name in args.names:
        run(name,args.street)

