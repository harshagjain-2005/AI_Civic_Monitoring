"""Instrument one matched application replay. Inclusive timers overlap."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import torch

from evaluation.evidence_stage2 import benchmark


class Profile:
    def __init__(self):
        self.samples = defaultdict(list)

    @contextmanager
    def timed(self, key):
        start = perf_counter()
        try:
            yield
        finally:
            self.samples[key].append(1000*(perf_counter()-start))

    def install(self, dp):
        from backend import evidence_media, incidents
        from garbage_monitoring.action_runtime import ActionStream
        from garbage_monitoring.release import Release
        from garbage_monitoring.vision import WasteDetector
        from ultralytics.engine.model import Model
        from ultralytics.trackers.byte_tracker import BYTETracker

        def measure(target, attr, label):
            original = getattr(target, attr)
            def wrapper(*args, **kwargs):
                with self.timed(label):
                    return original(*args, **kwargs)
            setattr(target, attr, wrapper)

        for target, attr, key in [
            (dp, "process_frame", "frame"), (dp, "update_zone_track", "zone_track"),
            (dp, "run_person_vehicle_detection", "actor_pass"),
            (dp, "get_zones_for_camera", "zone_read"),
            (BYTETracker, "update", "bytetrack"), (ActionStream, "step", "action_step"),
            (Release, "step", "release_step"), (WasteDetector, "detect", "waste_pass"),
            (incidents.Store, "encode", "archive_job"), (evidence_media, "video", "h264_validation"),
            (evidence_media, "jpeg", "archive_jpeg"), (dp, "create_verified_event", "zone_callback")
        ]:
            measure(target, attr, key)
        original_db = incidents.Store.db

        @contextmanager
        def db(store, write=False):
            with self.timed("db_write_scope" if write else "db_read_scope"):
                with original_db(store, write) as con:
                    yield con
        incidents.Store.db = db
        original_predict = Model.predict

        def predict(model, *args, **kwargs):
            result = original_predict(model, *args, **kwargs)
            label = "actor" if kwargs.get("mode") == "track" else "waste"
            for name, value in result[0].speed.items():
                self.samples[label+"_"+name].append(value)
            return result
        Model.predict = predict

    def report(self, path, dp):
        # Separate synchronized transfer microbenchmark, outside replay timing.
        if torch.cuda.is_available():
            for width in [640, 1280]:
                x = torch.zeros((1, (width*9//16+31)//32*32, width, 3), dtype=torch.uint8)
                for i in range(51):
                    torch.cuda.synchronize()
                    start = perf_counter()
                    x.to("cuda:0")
                    torch.cuda.synchronize()
                    if i:
                        self.samples[f"h2d_u8_{width}"].append(1000*(perf_counter()-start))
        metrics = {k:dict(n=len(values), p50_p95=np.percentile(values, [50,95]).tolist(),
                          mean=float(np.mean(values)), total=sum(values)) for k,values in self.samples.items()}
        data = dict(inclusive_ms=metrics, cv_threads=cv2.getNumThreads(), torch_threads=torch.get_num_threads(),
                    torch=str(torch.__version__), peak_allocated_mib=torch.cuda.max_memory_allocated()/2**20,
                    storage=dp.incidents.storage_health())
        (path/"profile.json").write_text(json.dumps(data, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--passes", type=int, default=2)
    args = parser.parse_args()
    benchmark(args.out, args.passes, Profile())

