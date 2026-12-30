"""Admin-only review. Use the host's existing authentication and CSRF hooks."""
from flask import Blueprint, Response, abort, g, jsonify, render_template, request
import cv2
import numpy as np
import re
import sqlite3
from .config import validate


def register_reviews(app, service, publish, save_policy=None, refresh=None, manager=None):
    from backend import auth
    bp = Blueprint("disposal", __name__)

    @bp.before_request
    @auth.admin_required
    def administrator():
        return None

    def get(uid):
        rows = service.storage().list(uid)
        if not rows:
            abort(404)
        return rows[0]

    def project(row):
        db = service.storage()
        image = db.frame(row["id"], row["interaction_frame"])
        if not image:
            raise OSError("No landing evidence")
        publish(row, image)
        db.projected(row["id"])
        if hasattr(service, "incidents"):
            service.incidents.sync_review(dict(row, projected=1))

    def recover():
        try:
            if hasattr(service, "incidents"):
                service.incidents.recover_reviews(service.storage())
            for row in service.storage().list(unprojected=True):
                project(row)
        except (OSError, sqlite3.Error) as exc:
            service.failure("history", exc)

    @bp.errorhandler(sqlite3.Error)
    @bp.errorhandler(OSError)
    def unavailable(exc):
        service.failure("storage", exc)
        return jsonify(error="Storage unavailable. Check monitoring health."), 503

    @bp.get("/admin/disposal")
    def panel():
        return render_template("disposal.html", mode=service.mode)

    @bp.get("/api/garbage/health")
    def health():
        # Read slot assignment independently. A previous frame in health is
        # not proof that a camera is still being analyzed.
        slots = None
        if manager is not None:
            slots = dict(active=manager.active_ai_camera_ids(), limit=manager.get_max_analyzed_cameras())
        with service.lock, service.health_lock:
            return jsonify(mode=service.mode, profile=service.cfg.get("profile", "original"),
                           registered_ai=slots, device=service.cfg["device"],
                           cameras=service.health, recent=list(service.recent))

    @bp.get("/api/garbage/reviews")
    def reviews():
        return jsonify(service.storage().list(before=request.args.get("before", type=float)))

    @bp.get("/api/garbage/reviews/<uid>")
    def details(uid):
        return jsonify(get(uid))

    @bp.get("/api/garbage/reviews/<uid>/frames/<int:idx>")
    def media(uid, idx):
        data = service.storage().frame(uid, idx)
        if not data:
            abort(404)
        if request.args.get("annotate") == "1":
            row = get(uid)
            im = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if im is None:
                abort(503)
            if row["timestamps"][idx] >= row["landed"]:
                w, h = row["size"]
                x,y,r,s = (
                    np.asarray(row["bbox"]) * ([im.shape[1]/w, im.shape[0]/h]*2)).astype(int)
                cv2.rectangle(im, (x,y), (r,s), (0,200,255), 2)
            cv2.putText(im, f"{row['action']} / {row['status']}", (12,25),
                        cv2.FONT_HERSHEY_SIMPLEX, .55, (0,200,255), 2)
            ok, buf = cv2.imencode(".jpg", im)
            if not ok:
                abort(503)
            data = buf.tobytes()
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control":"private, no-store"})

    @bp.post("/api/garbage/reviews/<uid>/decision")
    def decision(uid):
        args = request.get_json(silent=True)
        status = args.get("decision") if isinstance(args, dict) else None
        if status not in ("confirmed","rejected","inconclusive"):
            return jsonify(error="Choose confirmed, rejected or inconclusive"), 400
        with service.lock:
            row = get(uid)
            if row["status"] == "pending":
                if not service.storage().decide(uid, status, g.current_user["username"]):
                    return jsonify(error="Review changed or evidence missing"), 409
                row = get(uid)
            if row["status"] != status:
                return jsonify(error="Decision already recorded"), 409
            if status == "confirmed" and not row["projected"]:
                project(row)
            if hasattr(service, "incidents"):
                service.incidents.sync_review(get(uid))
            return jsonify(get(uid))

    @bp.route("/api/garbage/policies/<cid>", methods=["GET","PUT"])
    def policies(cid):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", cid):
            abort(400)
        cid = cid.lower()
        if request.method == "PUT":
            try:
                return jsonify((save_policy or service.configure)(cid, request.get_json(silent=True)))
            except OSError:
                return jsonify(error="Could not persist disposal zones."), 500
            except RuntimeError as exc:
                return jsonify(error=str(exc)), 409
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
        if refresh:
            refresh()
        return jsonify(validate(service.policies.get(cid, {})))

    app.register_blueprint(bp)
    recover()
