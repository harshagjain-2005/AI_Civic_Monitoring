"""Accelerated source-time stress check. This does not exercise decoding or GPU."""
import argparse
import json
from time import perf_counter
from garbage_monitoring.temporal import Reasoner
from garbage_monitoring.config import settings


def stress(hours, fps):
    cfg = settings()
    engine = Reasoner(cfg, {"monitored_zones":[[[0,0],[1,0],[1,1],[0,1]]]})
    peak = 0
    start = perf_counter()
    frames = int(hours*3600*fps)
    alerts = 0
    for i in range(frames):
        # Rotate actor and object IDs independently. The physical item never moves.
        x = 25 + i%200
        actor = dict(id=i//200, label="person", bbox=(x-12,10,x+12,135))
        obj = dict(id=i//50, label="can", bbox=(100,100,112,112), confidence=.90)
        events = engine.step(i/fps,(640,360),[actor],[obj])
        peak = max(peak,len(engine.tracks))
        alerts += len(events)
    print(json.dumps(dict(source_hours=hours,observations=frames,peak_live_tracks=peak,
                          alerts=alerts,elapsed_seconds=round(perf_counter()-start,3))))
    if alerts or peak > 1+int(cfg["maximum_observation_gap_seconds"]*fps/50+1):
        raise RuntimeError("Bystander or state expiry regression")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=float,default=8)
    p.add_argument("--fps",type=int,default=10)
    args = p.parse_args()
    stress(args.hours,args.fps)
