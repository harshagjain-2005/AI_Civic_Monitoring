"""Explicit, local-only person, vehicle and waste detector selection."""
import hashlib
import os

from .paths import DETECTORS

SHA = "646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b"
LABELS = {0:"person", 2:"car", 3:"motorcycle", 5:"bus", 7:"truck"}
WASTE_SHA = "fc720b56ffec6dacc33f02bf716e13f2d2e66324530a816be824b734a1375886"
DEMO_SHA = "9ac65ebd66016cd6fa93d29546617bd5065ab8cd71b49f3c2c1a130b285a26ef"
WASTE_CLASSES = ["can","lifesaver","mask","plasticbottle","plasticbottlecap",
                 "plasticcover","thermocoal","wood"]


def waste_info(model):
    return getattr(model, "__dict__", {}).get("_civic_waste", {
        "active": "original" if model is not None else "unavailable",
        "label": "local waste v8n", "fallback": None})


def load_waste(loader, *, general=False):
    request = os.getenv("CIVICGUARD_WASTE_PROFILE", "original").strip().lower()
    failure = None
    if not general and os.getenv("CIVICGUARD_GARBAGE_PROFILE") == "academic_demo":
        try:
            source = DETECTORS / "garbage_demo_yolo26n.pt"
            with source.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != DEMO_SHA:
                    raise ValueError("Academic Demo checkpoint integrity failure")
            model = loader(str(source))
            if model.task != "detect" or model.names != {0: "garbage"}:
                raise ValueError("Unexpected Academic Demo class map")
            model._civic_waste = dict(active="academic_demo", label="YOLO26n garbage",
                                      sha256=DEMO_SHA, fallback=None)
            return model
        except Exception as exc:
            failure = type(exc).__name__
    elif request == "litter26n":
        try:
            source = DETECTORS / "litter26n.pt"
            with source.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != WASTE_SHA:
                    raise ValueError("Waste checkpoint integrity failure")
            model = loader(str(source))
            if model.task != "detect" or model.names != dict(enumerate(WASTE_CLASSES)):
                raise ValueError("Wrong waste vocabulary")
            model._civic_waste = dict(active=request,label="YOLO26n litter pilot",fallback=None)
            return model
        except Exception as exc:
            failure = type(exc).__name__
    elif request != "original":
        failure = "UnknownProfile"
    model = loader(str(DETECTORS / "best.pt"), str(DETECTORS / "best_openvino_model"))
    if failure:
        print(f"[WARN] Waste profile unavailable ({failure}), using local v8n")
        model._civic_waste = dict(active="original",label="local waste v8n",fallback=failure)
    return model


def info(model):
    return getattr(model, "__dict__", {}).get("_civic_actor", {
        "active": "yolov8n" if model is not None else "unavailable",
        "label": "YOLOv8n COCO", "fallback": None})


def load(loader):
    request = os.getenv("CIVICGUARD_ACTOR_PROFILE", "yolov8n").strip().lower()
    failure = None
    if request == "yolo26s":
        try:
            source = DETECTORS / "yolo26s.pt"
            with source.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
                    raise ValueError("Actor checkpoint integrity failure")
            model = loader(str(source))
            if model.task != "detect" or any(model.names[i] != name for i,name in LABELS.items()):
                raise ValueError("Unexpected detector class map")
            model._civic_actor = dict(active=request, label="YOLO26s COCO", fallback=None)
            return model
        except Exception as exc:
            failure = type(exc).__name__
    elif request != "yolov8n":
        failure = "UnknownProfile"
    if failure:
        print(f"[WARN] Actor profile unavailable ({failure}), using YOLOv8n")
    model = loader(str(DETECTORS / "yolov8n.pt"), str(DETECTORS / "yolov8n_openvino_model"))
    if failure:
        model._civic_actor = dict(active="yolov8n", label="YOLOv8n COCO", fallback=failure)
    return model


def association_floor(model, size, gate):
    # Only parking at the evaluated resolution. Decision gates still apply after tracking.
    return min(.10, gate) if size == 1280 and info(model)["active"] == "yolo26s" else gate
