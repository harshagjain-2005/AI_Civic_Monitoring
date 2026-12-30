"""Summarize completed runs, checking validation identities and observations."""
import argparse
import json
from pathlib import Path

from .iwdd import summarize
from .iwdd_dev import LOCK, load_dev
from .iwdd_download import ROOT
from training.iwdd_train import event_metrics
from garbage_monitoring.video_features import MODELS, digest


def report(work):
    results = {}
    rows = load_dev()
    for name in ("fit01","fit02"):
        results[name] = json.loads((work/name/"selection.json").read_text())
        for c in results[name]["candidates"]:
            if c["sha256"]!=digest(work/name/c["file"]):
                raise ValueError("Training artifact mismatch")
    selected = results["fit02"]["selected"]
    if selected["sha256"]!=digest(MODELS/"iwdd_action.pt"):
        raise ValueError("Export mismatch")
    folder = work/"action"
    summary = json.loads((folder/"summary.json").read_text())
    source = []
    all_events = []
    cases = []
    for x in rows:
        stem = Path(x["path"]).stem
        run = json.loads((folder/(stem+".json")).read_text())
        if run["health"].get("failures"):
            raise ValueError(f"Invalid action replay on {stem}")
        if not run["health"]["action_active"] or run["sha256"]!=x["sha256"]:
            raise ValueError("Wrong source or inactive profile")
        baseline = Path("outputs/iwdd_phase/hybrid")/(stem+".trace")
        if baseline.exists():
            before = [f["t"] for f in json.loads(baseline.read_text())]
            after = [f["t"] for f in json.loads((folder/(stem+".trace")).read_text())]
            if before!=after:
                raise ValueError(f"Sampling mismatch {stem}")
        for e in run["events"]:
            if e.get("action_sha256")!=selected["sha256"]:
                raise ValueError("Wrong model")
            cases.append(dict(clip=stem,release=e["release"],decision=e["time"],
                              onset=x["onset"],score=e["confidence"],
                              post_roll_truncated=e["post_roll_truncated"]))
        x["seconds"] = run["source_seconds"]
        all_events.append(run["events"])
        source.append((json.loads((ROOT/x["label"]).read_text()),run))
    if summarize(source)!=summary:
        raise ValueError("Score mismatch")
    metrics = event_metrics(rows,all_events)
    if any(summary[key]!=metrics[key] for key in ("tp","fp","fn","duplicates","negative_alerts")):
        raise ValueError("One-to-one event counts disagree")
    results.update(validation_sha256=LOCK,integrated=summary,breakdown=metrics,events=cases)
    return results


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("work",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    result = report(args.work)
    args.output.write_text(json.dumps(result,indent=2)+"\n")
    print(result["integrated"],result["breakdown"])
