"""Development-only decoder study using frozen heads and cached validation features."""
import json
from pathlib import Path
import torch

from garbage_monitoring.video_features import digest
from garbage_monitoring.action_model import ActionHead
from training.iwdd_features import corpus
from training.iwdd_train import features, predict, event_metrics, decode

BASE = Path("outputs/iwdd_training/fit02")


def main():
    torch.set_num_threads(2)
    dev = features(corpus(),"mc3_18","validation","cpu")
    selection = json.loads((BASE/"selection.json").read_text())
    scores = {}
    for variant in ("motion","context"):
        row = next(x for x in selection["candidates"] if x["name"]=="mc3_18" and x["variant"]==variant)
        path = BASE/row["file"]
        if digest(path)!=row["sha256"]:
            raise ValueError("Checkpoint changed")
        head = ActionHead(variant)
        head.load_state_dict(torch.load(path,map_location="cpu",weights_only=True)["state"])
        scores[variant] = predict(head,dev)
    context,offset = scores["context"]
    motion,_ = scores["motion"]
    rows,times = dev[:2]
    results = []
    # Relative weights and thresholds are chosen using development data only.
    for mix in (0.,.25,.5,.75):
        score = context*(1-mix)+motion*mix
        for support in (0.,.5,.7):
            # Optional confirmation by the preceding overlapping window.
            gated = score.copy()
            if support:
                gated[:,0] = 0
                gated[:,1:] *= score[:,:-1]>=support
            for th in (.70,.75,.8,.85,.875,.90,.925,.95,.975,.99):
                events = decode(times,gated,offset,th)
                metrics = event_metrics(rows,events)
                results.append(dict(motion_weight=mix,prior_support=support,threshold=th,**metrics))
    report = dict(development_clips=len(rows),candidates=len(results),grid=results)
    # Separate a weak response from timing and rearm failures on validation.
    errors = dict(no_window=0,below_threshold=0,only_off_target=0,suppressed_match=0,matched=0)
    baseline = decode(times,context,offset,.90)
    for row,t,p,d,events in zip(rows,times,context,offset,baseline,strict=True):
        if row["onset"]<0:
            continue
        real = t[:,1]>0
        candidates = [min(center+delta,now-.3) for (center,now),score,delta in
                      zip(t[real],p[real],d[real],strict=True) if float(score)>=.90]
        if not real.any():
            reason = "no_window"
        elif not candidates:
            reason = "below_threshold"
        elif not any(abs(x-row["onset"])<=2 for x in candidates):
            reason = "only_off_target"
        elif not any(abs(e["release"]-row["onset"])<=2 for e in events):
            reason = "suppressed_match"
        else:
            reason = "matched"
        errors[reason] += 1
    report["positive_diagnostics"] = errors
    print("positive_diagnostics",errors)
    report["baseline"] = next(x for x in results if x["motion_weight"]==0 and x["prior_support"]==0
                              and x["threshold"]==.9)
    for limit in (0,1,2):
        eligible = [x for x in results if x["negative_alerts"]<=limit]
        report[f"limit_{limit}"] = max(eligible,key=lambda x:(x["f1"],-x["fp"],-x["motion_weight"]))
    for key in ("baseline","limit_0","limit_1","limit_2"):
        print(key,report[key])
    (Path("outputs/iwdd_independent")/"development.json").write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
