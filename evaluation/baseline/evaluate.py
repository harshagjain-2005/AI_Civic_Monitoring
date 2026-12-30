"""
evaluation.baseline.evaluate — Reproducible Baseline Performance Evaluation Harness
==========================================================================
Non-destructive, isolated evaluation script for CivicGuard AI.

Evaluates:
  1. Garbage Object-Detection Baseline: `best.pt` on `datasets/test_detection.yaml`
     (126 test images, 195 ground-truth bounding boxes) at production conf=0.60
     and standard full-curve conf=0.001.
  2. Event-Level Surveillance Pipeline Baseline: unmodified `dashboard_pro`
     detection, ByteTrack tracking, spatial zones (`config/zones_config.json`), and
     temporal state machines across:
       - `jogja_margo_baseline.mp4` (calibrated 1280x720 public CCTV)
       - `seoul_spatic46_baseline.mp4` (uncalibrated wall mode + global-zone check)
       - `caltrans_la196_baseline.mp4` (uncalibrated night freeway negative clip)
       - `runs/detect/runs/parking_test/parking_test.avi` (existing repo AVI #1)
       - `runs/detect/runs/parking_test-2/parking_test.avi` (existing repo AVI #2)

Strictly isolated from production logs, evidence, models, and `config/zones_config.json`.
"""

import csv
import json
import os
import shutil
import sys
import time
import cv2
import numpy as np

from backend.paths import ROOT

ROOT_DIR = str(ROOT)
EVAL_DIR = os.path.join(ROOT_DIR, "evaluation", "baseline")
SANDBOX_DIR = os.path.join(EVAL_DIR, "_run_sandbox")
LOGS_OUT_DIR = os.path.join(EVAL_DIR, "logs")
REPORTS_OUT_DIR = os.path.join(EVAL_DIR, "reports")
ANNOTATIONS_DIR = os.path.join(EVAL_DIR, "annotations")
FAILURE_DIR = os.path.join(EVAL_DIR, "failure_cases")

os.makedirs(LOGS_OUT_DIR, exist_ok=True)
os.makedirs(REPORTS_OUT_DIR, exist_ok=True)
for _cat in ("trespassing", "no_parking", "littering"):
    os.makedirs(os.path.join(FAILURE_DIR, _cat), exist_ok=True)

# Clean isolated runtime sandbox BEFORE importing dashboard_pro
if os.path.exists(SANDBOX_DIR):
    shutil.rmtree(SANDBOX_DIR, ignore_errors=True)
os.makedirs(os.path.join(SANDBOX_DIR, "logs"), exist_ok=True)
for _c in ("garbage", "trespassing", "noparking"):
    os.makedirs(os.path.join(SANDBOX_DIR, "evidence", _c), exist_ok=True)

os.makedirs(os.path.join(SANDBOX_DIR, "ultralytics_cfg"), exist_ok=True)
os.environ["YOLO_CONFIG_DIR"] = os.path.join(SANDBOX_DIR, "ultralytics_cfg")
os.environ["CIVICGUARD_ZONES_CONFIG"] = os.path.join(ROOT_DIR, "config/zones_config.json")
os.environ["CIVICGUARD_CAMERAS_CONFIG"] = os.path.join(ROOT_DIR, "config", "cameras.json")
os.environ["CIVICGUARD_EVIDENCE_DIR"] = os.path.join(SANDBOX_DIR, "evidence")
os.environ["CIVICGUARD_LOGS_DIR"] = os.path.join(SANDBOX_DIR, "logs")
os.environ["CIVICGUARD_HISTORY_FILE"] = os.path.join(SANDBOX_DIR, "logs", "violation_history.json")
os.environ["CIVICGUARD_ALERTS_FILE"] = os.path.join(SANDBOX_DIR, "logs", "alerts.txt")
os.environ["CIVICGUARD_AUTH_DB"] = os.path.join(SANDBOX_DIR, "users.db")
os.environ["CIVICGUARD_AUTH_LOG"] = os.path.join(SANDBOX_DIR, "logs", "auth_audit.log")
os.environ["CIVICGUARD_SECRET_KEY"] = "baseline-eval-isolated-key-do-not-use-prod"

from backend import dashboard as dp
from ultralytics import YOLO


def reset_pipeline_state():
    dp._reset_tracking_state()
    dp.violation_history.clear()
    dp._next_event_id = 1
    dp.active_event = None
    dp.last_alert = "No Active Alerts"
    for cat in ("garbage", "trespassing", "noparking"):
        d = os.path.join(SANDBOX_DIR, "evidence", cat)
        if os.path.isdir(d):
            for fn in os.listdir(d):
                try:
                    os.remove(os.path.join(d, fn))
                except OSError:
                    pass


def safe_div(num, den):
    return round(num / den, 4) if den > 0 else None


def compute_prf(tp, fp, fn):
    p = safe_div(tp, tp + fp)
    r = safe_div(tp, tp + fn)
    f1 = None
    if p is not None and r is not None and (p + r) > 0:
        f1 = round(2 * p * r / (p + r), 4)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def evaluate_garbage_object_detector():
    """Runs unmodified best.pt on datasets/test_detection.yaml (126 images)."""
    yaml_path = os.path.join(ROOT_DIR, "datasets", "test_detection.yaml")
    weights_path = os.path.join(ROOT_DIR, "models", "detectors", "best.pt")
    if not (os.path.isfile(yaml_path) and os.path.isfile(weights_path)):
        return {"error": "Missing test_detection.yaml or best.pt"}

    det_out = {}
    for label, conf_val in (("production_conf_0.60", dp.GARBAGE_CONFIDENCE), ("standard_conf_0.001", 0.001)):
        m = YOLO(weights_path)
        res = m.val(
            data=yaml_path,
            split="test",
            conf=conf_val,
            imgsz=640,
            device="cpu",
            project=os.path.join(SANDBOX_DIR, "yolo_val"),
            name=label,
            exist_ok=True,
            verbose=False,
            plots=False,
        )
        names = getattr(res, "names", m.names)
        per_class = {}
        try:
            ap_class_index = res.box.ap_class_index
            for idx_pos, cls_idx in enumerate(ap_class_index):
                cname = names[int(cls_idx)] if isinstance(names, dict) else names[int(cls_idx)]
                p_i, r_i, ap50_i, ap_i = res.box.class_result(idx_pos)
                per_class[cname] = {
                    "precision": round(float(p_i), 4),
                    "recall": round(float(r_i), 4),
                    "mAP50": round(float(ap50_i), 4),
                    "mAP50_95": round(float(ap_i), 4),
                }
        except Exception as exc:
            per_class = {"error": str(exc)}

        det_out[label] = {
            "conf_threshold": conf_val,
            "precision": round(float(res.box.mp), 4),
            "recall": round(float(res.box.mr), 4),
            "mAP50": round(float(res.box.map50), 4),
            "mAP50_95": round(float(res.box.map), 4),
            "per_class": per_class,
        }
    return det_out


def run_video_baseline(video_spec: dict):
    """Runs unmodified dp.process_frame() across all frames of one video."""
    video_path = os.path.join(ROOT_DIR, video_spec["path"])
    if not os.path.isfile(video_path):
        return {"video": video_spec["name"], "error": f"File missing: {video_path}"}

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return {"video": video_spec["name"], "error": "Failed to open via cv2.VideoCapture"}

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video_fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    reset_pipeline_state()

    # Fresh unmodified YOLO instances per video run to prevent cross-video ByteTrack state leakage
    fresh_g = YOLO(os.path.join(ROOT_DIR, "models", "detectors", "best.pt"))
    fresh_c = YOLO(os.path.join(ROOT_DIR, "models/detectors/yolov8n.pt"))

    cam_id = video_spec.get("camera_id")
    use_global = video_spec.get("mode", "global") == "global"

    ctx = None if use_global else {
        "camera_id": cam_id,
        "camera_name": video_spec["name"],
        "garbage_tracks": {},
        "trespass_tracks": {},
        "nopark_tracks": {},
        "last_garbage_save": 0.0,
        "last_trespass_save": 0.0,
        "last_nopark_save": 0.0,
        "garbage_model": fresh_g,
        "coco_model": fresh_c,
        "zones": dp.get_zones_for_camera(cam_id, width, height),
    }

    if use_global:
        dp.garbage_model = fresh_g
        dp.coco_model = fresh_c
        dp.models_loaded = True

    stats = {
        "video": video_spec["name"],
        "mode": video_spec.get("mode", "global"),
        "camera_id": cam_id,
        "resolution": f"{width}x{height}",
        "video_fps": round(video_fps, 2),
        "frames_total_header": total_frames,
        "frames_processed": 0,
        "garbage_boxes_total": 0,
        "person_boxes_total": 0,
        "vehicle_boxes_total": 0,
        "unique_garbage_ids": set(),
        "unique_person_ids": set(),
        "unique_vehicle_ids": set(),
        "fallback_position_ids": 0,
        "events": [],
        "zone_configured": True if use_global else bool(ctx["zones"].get("configured")),
    }

    # Lightweight non-intrusive observer wrapping original detection functions & create_verified_event
    orig_g_fn = dp.run_garbage_detection
    orig_pv_fn = dp.run_person_vehicle_detection
    orig_ev_fn = dp.create_verified_event
    frame_idx = -1
    keyframe_dir = os.path.join(SANDBOX_DIR, "keyframes", video_spec["run_key"])
    os.makedirs(keyframe_dir, exist_ok=True)
    event_frames_dir = os.path.join(EVAL_DIR, "visualizations", "predicted_events", video_spec["run_key"])
    os.makedirs(event_frames_dir, exist_ok=True)
    _latest_ev_meta = {}

    def _obs_g(frm, model=None):
        dets = orig_g_fn(frm, model=model)
        stats["garbage_boxes_total"] += len(dets)
        for d in dets:
            stats["unique_garbage_ids"].add(d["id"])
        return dets

    def _obs_pv(frm, model=None):
        persons, vehicles = orig_pv_fn(frm, model=model)
        stats["person_boxes_total"] += len(persons)
        stats["vehicle_boxes_total"] += len(vehicles)
        for p in persons:
            stats["unique_person_ids"].add(p["id"])
        for v in vehicles:
            stats["unique_vehicle_ids"].add(v["id"])
            if v.get("track_source") == "fallback_position":
                stats["fallback_position_ids"] += 1
        return persons, vehicles

    def _obs_ev(violation, category, confidence, risk, frame, bbox, persistence, association=None, evidence_dir=None, camera_id=None, camera_name=None, track_id=None):
        saved = orig_ev_fn(violation, category, confidence, risk, frame, bbox, persistence, association=association, evidence_dir=evidence_dir, camera_id=camera_id, camera_name=camera_name, track_id=track_id)
        if saved and "id" in saved:
            _latest_ev_meta[saved["id"]] = {
                "pred_bbox": [int(x) for x in bbox] if bbox else None,
            }
        return saved

    dp.run_garbage_detection = _obs_g
    dp.run_person_vehicle_detection = _obs_pv
    dp.create_verified_event = _obs_ev

    t0 = time.perf_counter()
    try:
        while True:
            ok, frm = cap.read()
            if not ok or frm is None:
                break
            frame_idx += 1
            before_n = len(dp.violation_history)
            annotated = dp.process_frame(frm, ctx=ctx, video_ts_sec=(float(frame_idx) / max(1.0, video_fps)))
            after_n = len(dp.violation_history)
            stats["frames_processed"] += 1

            step = max(1, int(round(video_fps * 5)))
            if frame_idx % step == 0 or (frame_idx == 380 and "jogja" in video_spec["run_key"]):
                cv2.imwrite(os.path.join(keyframe_dir, f"f{frame_idx:04d}.jpg"), annotated)

            if after_n > before_n:
                for ev in dp.violation_history[before_n:after_n]:
                    ev_copy = dict(ev)
                    ev_copy["video_frame"] = frame_idx
                    ev_copy["video_ts_sec"] = round(frame_idx / video_fps, 2)
                    meta = _latest_ev_meta.get(ev_copy.get("id"), {})
                    if meta.get("pred_bbox"):
                        ev_copy["pred_bbox"] = meta["pred_bbox"]
                    snap_name = f"ev_{ev_copy['id']:03d}_{ev_copy['category']}_f{frame_idx:04d}.jpg"
                    snap_path = os.path.join(event_frames_dir, snap_name)
                    cv2.imwrite(snap_path, annotated)
                    ev_copy["eval_snapshot"] = os.path.relpath(snap_path, ROOT_DIR).replace("\\", "/")
                    stats["events"].append(ev_copy)
    finally:
        dp.run_garbage_detection = orig_g_fn
        dp.run_person_vehicle_detection = orig_pv_fn
        dp.create_verified_event = orig_ev_fn
        cap.release()

    elapsed = max(1e-6, time.perf_counter() - t0)
    stats["processing_time_sec"] = round(elapsed, 2)
    stats["processing_fps"] = round(stats["frames_processed"] / elapsed, 2)
    stats["unique_garbage_ids"] = len(stats["unique_garbage_ids"])
    stats["unique_person_ids"] = len(stats["unique_person_ids"])
    stats["unique_vehicle_ids"] = len(stats["unique_vehicle_ids"])
    return stats


def _pred_matches_gt_region(pred: dict, gt: dict) -> bool:
    bbox = pred.get("pred_bbox")
    region = gt.get("gt_region")
    if not (bbox and region and len(bbox) == 4 and len(region) == 4):
        return True  # Fallback only if bbox absent
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    x1, y1, x2, y2 = region
    # Generous 30px spatial tolerance around GT object region so minor drift still matches the same target object
    pad = 30.0
    return (x1 - pad) <= cx <= (x2 + pad) and (y1 - pad) <= cy <= (y2 + pad)


def match_predictions_to_ground_truth(all_runs: list, gt_path: str):
    """
    Matching Rules (1-to-1 greedy, video + category + spatial target + timing tolerance):
      - Same video filename and category ('trespassing', 'noparking', 'littering').
      - Predicted video_ts_sec lies within [start_sec - tol, end_sec + tol], tol = 3.0s.
      - Predicted bounding-box center lies inside/near GT target `gt_region` (prevents
        crediting a duplicate white-car trigger against missed parked motorcycles).
      - Each confirmed GT event can match at most ONE predicted event (earliest match).
      - Duplicate re-triggers and out-of-region events count as FP.
    """
    with open(gt_path, "r", encoding="utf-8") as f:
        gt_doc = json.load(f)

    tol = float(gt_doc["metadata"]["matching_rules"]["time_tolerance_sec"])
    confirmed_gt = [g for g in gt_doc["events"] if g["status"] == "confirmed"]
    uncertain_gt = [g for g in gt_doc["events"] if g["status"] == "uncertain"]

    primary_runs = [r for r in all_runs if r.get("is_primary", True)]
    preds = []
    for run in primary_runs:
        for ev in run.get("events", []):
            preds.append({
                "video": run["video"],
                "category": ev["category"],
                "video_ts_sec": ev["video_ts_sec"],
                "video_frame": ev["video_frame"],
                "track_id": ev.get("track_id"),
                "confidence": ev.get("confidence"),
                "pred_bbox": ev.get("pred_bbox"),
                "eval_snapshot": ev.get("eval_snapshot"),
                "id": ev.get("id"),
            })

    matched_gt_ids = set()
    matched_details = []
    fp_events = []
    uncertain_hits = []

    preds_sorted = sorted(preds, key=lambda x: (x["video"], x["video_ts_sec"], x["id"]))
    for p in preds_sorted:
        hit_gt = None
        for g in confirmed_gt:
            if g["event_id"] in matched_gt_ids:
                continue
            if g["video"] == p["video"] and g["category"] == p["category"]:
                if (g["start_sec"] - tol) <= p["video_ts_sec"] <= (g["end_sec"] + tol):
                    if _pred_matches_gt_region(p, g):
                        hit_gt = g
                        break

        if hit_gt is not None:
            matched_gt_ids.add(hit_gt["event_id"])
            delay = round(max(0.0, p["video_ts_sec"] - hit_gt["start_sec"]), 2)
            matched_details.append({"pred": p, "gt": hit_gt, "delay_sec": delay})
            continue

        dup_of = None
        for g in confirmed_gt:
            if g["event_id"] in matched_gt_ids and g["video"] == p["video"] and g["category"] == p["category"]:
                if (g["start_sec"] - tol) <= p["video_ts_sec"] <= (g["end_sec"] + tol) and _pred_matches_gt_region(p, g):
                    dup_of = g["event_id"]
                    break

        hit_unc = None
        if dup_of is None:
            for u in uncertain_gt:
                if u["video"] == p["video"] and u["category"] == p["category"]:
                    if (u["start_sec"] - tol) <= p["video_ts_sec"] <= (u["end_sec"] + tol) and _pred_matches_gt_region(p, u):
                        hit_unc = u["event_id"]
                        break

        if hit_unc:
            uncertain_hits.append({"pred": p, "uncertain_gt": hit_unc})

        fp_events.append({**p, "fp_reason": f"duplicate_of:{dup_of}" if dup_of else (f"uncertain_zone_region:{hit_unc}" if hit_unc else "spurious_fp")})

    fn_events = [g for g in confirmed_gt if g["event_id"] not in matched_gt_ids]

    metrics = {}
    for cat in ("trespassing", "noparking", "littering"):
        cat_gt = [g for g in confirmed_gt if g["category"] == cat]
        tp = sum(1 for m in matched_details if m["pred"]["category"] == cat)
        fp = sum(1 for f in fp_events if f["category"] == cat)
        fn = sum(1 for fn_e in fn_events if fn_e["category"] == cat)
        delays = [m["delay_sec"] for m in matched_details if m["pred"]["category"] == cat]
        m_dict = compute_prf(tp, fp, fn)
        m_dict["gt_confirmed_count"] = len(cat_gt)
        m_dict["avg_delay_sec"] = round(sum(delays) / len(delays), 2) if delays else None
        m_dict["duplicate_fps"] = sum(1 for f in fp_events if f["category"] == cat and str(f["fp_reason"]).startswith("duplicate_of:"))
        m_dict["uncertain_region_hits"] = sum(1 for u in uncertain_hits if u["pred"]["category"] == cat)
        if len(cat_gt) == 0:
            m_dict["recall"] = None
            m_dict["f1"] = None
            m_dict["precision"] = 0.0 if fp > 0 else None
            m_dict["note"] = "Insufficient positive ground-truth events (0 confirmed GT in available videos)"
        metrics[cat] = m_dict

    return {
        "metrics_by_category": metrics,
        "matched_tp": matched_details,
        "false_positives": fp_events,
        "false_negatives": fn_events,
        "uncertain_region_hits": uncertain_hits,
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="CivicGuard AI Reproducible Baseline Evaluation")
    parser.add_argument("--refresh-video", help="Re-run only one run_key and update existing baseline_results.json cleanly")
    parser.add_argument("--recompute-matching", action="store_true", help="Recompute GT matching and summary metrics from existing baseline_results.json")
    args = parser.parse_args()

    out_json = os.path.join(LOGS_OUT_DIR, "baseline_results.json")
    video_specs = [
        {
            "run_key": "jogja_calibrated",
            "name": "jogja_margo_baseline.mp4",
            "path": os.path.join("evaluation", "baseline", "clips", "jogja_margo_baseline.mp4"),
            "mode": "global",  # config/zones_config.json was calibrated for this exact 1280x720 camera
            "camera_id": "cam_id_jogja_margo",
            "is_primary": True,
        },
        {
            "run_key": "seoul_wall_uncalibrated",
            "name": "seoul_spatic46_baseline.mp4",
            "path": os.path.join("evaluation", "baseline", "clips", "seoul_spatic46_baseline.mp4"),
            "mode": "camera_wall",
            "camera_id": "cam_kr_spatic_46",
            "is_primary": True,
        },
        {
            "run_key": "seoul_legacy_global",
            "name": "seoul_spatic46_baseline.mp4 (Legacy Single-Source Global Zones Check)",
            "path": os.path.join("evaluation", "baseline", "clips", "seoul_spatic46_baseline.mp4"),
            "mode": "global",
            "camera_id": None,
            "is_primary": False,
        },
        {
            "run_key": "caltrans_wall_uncalibrated",
            "name": "caltrans_la196_baseline.mp4",
            "path": os.path.join("evaluation", "baseline", "clips", "caltrans_la196_baseline.mp4"),
            "mode": "camera_wall",
            "camera_id": "cam_us_caltrans_la196",
            "is_primary": True,
        },
        {
            "run_key": "parking_test_1",
            "name": "runs/detect/runs/parking_test/parking_test.avi",
            "path": os.path.join("runs", "detect", "runs", "parking_test", "parking_test.avi"),
            "mode": "global",
            "camera_id": None,
            "is_primary": True,
        },
        {
            "run_key": "parking_test_2",
            "name": "runs/detect/runs/parking_test-2/parking_test.avi",
            "path": os.path.join("runs", "detect", "runs", "parking_test-2", "parking_test.avi"),
            "mode": "global",
            "camera_id": None,
            "is_primary": True,
        },
    ]

    print("=" * 68)
    print("CIVICGUARD AI — REPRODUCIBLE BASELINE EVALUATION")
    print("=" * 68)

    if args.recompute_matching and os.path.isfile(out_json):
        with open(out_json, "r", encoding="utf-8") as f:
            prev = json.load(f)
        obj_det_metrics = prev["object_detection_test_dataset"]
        video_runs = prev["video_runs"]
    elif args.refresh_video and os.path.isfile(out_json):
        with open(out_json, "r", encoding="utf-8") as f:
            prev = json.load(f)
        obj_det_metrics = prev["object_detection_test_dataset"]
        video_runs = prev["video_runs"]
        for i, spec in enumerate(video_specs):
            if spec["run_key"] == args.refresh_video:
                print(f"\nRefreshing video run: {spec['run_key']}...")
                r = run_video_baseline(spec)
                r["run_key"] = spec["run_key"]
                r["is_primary"] = spec["is_primary"]
                idx_old = next((k for k, vr in enumerate(video_runs) if vr.get("run_key") == spec["run_key"]), None)
                if idx_old is not None:
                    video_runs[idx_old] = r
                else:
                    video_runs.append(r)
    else:
        print("\n[1/3] Running Garbage Detector (best.pt) validation on datasets/test_detection.yaml (126 images)...")
        obj_det_metrics = evaluate_garbage_object_detector()
        print(json.dumps(obj_det_metrics, indent=2))
        print("\n[2/3] Running unmodified pipeline across videos...")
        video_runs = []
        for spec in video_specs:
            print(f"  -> Processing {spec['run_key']} ({spec['path']}) [{spec['mode']}]...", flush=True)
            r = run_video_baseline(spec)
            r["run_key"] = spec["run_key"]
            r["is_primary"] = spec["is_primary"]
            video_runs.append(r)
            print(f"     done: frames={r.get('frames_processed')} fps={r.get('processing_fps')} events={len(r.get('events', []))}", flush=True)

    print("\n[3/3] Matching predictions against ground_truth_events.json...")
    gt_path = os.path.join(ANNOTATIONS_DIR, "ground_truth_events.json")
    eval_summary = match_predictions_to_ground_truth(video_runs, gt_path)

    full_output = {
        "config": {
            "GARBAGE_CONFIDENCE": dp.GARBAGE_CONFIDENCE,
            "PERSON_CONFIDENCE": dp.PERSON_CONFIDENCE,
            "VEHICLE_CONFIDENCE": dp.VEHICLE_CONFIDENCE,
            "MIN_ASSOCIATION_FRAMES": dp.MIN_ASSOCIATION_FRAMES,
            "MIN_SEPARATION_FRAMES": dp.MIN_SEPARATION_FRAMES,
            "MIN_STATIONARY_FRAMES": dp.MIN_STATIONARY_FRAMES,
            "MIN_GARBAGE_PERSISTENCE": dp.MIN_GARBAGE_PERSISTENCE,
            "VERIFY_FRAMES": dp.VERIFY_FRAMES,
            "STATIONARY_MOVEMENT_PIXELS": dp.STATIONARY_MOVEMENT_PIXELS,
            "STATIONARY_WINDOW_FRAMES": dp.STATIONARY_WINDOW_FRAMES,
            "TRACK_GRACE_FRAMES": dp.TRACK_GRACE_FRAMES,
            "EVIDENCE_COOLDOWN": dp.EVIDENCE_COOLDOWN,
            "TRESPASS_ZONE": dp.TRESPASS_ZONE.tolist(),
            "NO_PARKING_ZONE": dp.NO_PARKING_ZONE.tolist(),
        },
        "object_detection_test_dataset": obj_det_metrics,
        "video_runs": video_runs,
        "event_evaluation": eval_summary,
    }

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(full_output, f, indent=2)

    print(f"\nSaved full baseline results to {out_json}")
    print("\n=== EVENT METRICS SUMMARY (PRIMARY RUNS) ===")
    print(json.dumps(eval_summary["metrics_by_category"], indent=2))


if __name__ == "__main__":
    main()
