"""Session authenticated incident archive. Never accept a client-supplied file path."""
from datetime import datetime
import json
import sqlite3
import time

from flask import Blueprint, abort, g, jsonify, request, send_file

from . import auth, demo_cleanup, evidence_media as media
from .camera_manager import MODE_OFF
from .incidents import category


def register(app, store, manager, delete_demo=None):
    bp = Blueprint("dossier", __name__, url_prefix="/api/incidents")

    @bp.after_request
    def private(response):
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @bp.errorhandler(sqlite3.Error)
    def unavailable(exc):
        return jsonify(error="Incident archive unavailable"), 503

    def admin():
        return g.current_user["role"] == "admin"

    def access():
        # Only projected, accepted disposal alerts are visible to operators.
        return "1" if admin() else """(json_extract(meta,'$.publication') IS NOT 'ai_demo' AND
            (json_extract(meta,'$.review_id') IS NULL OR review='accepted'))"""

    def lookup(db, uid):
        row = db.execute("SELECT * FROM incidents WHERE id=? AND "+access(), (uid,)).fetchone()
        if not row:
            abort(404)
        return row

    def visible_assets():
        return "1" if admin() else """(json_extract(i.meta,'$.review_id') IS NULL
                                         OR a.role IN ('annotated','historical'))"""

    def validate(asset, verify=False):
        try:
            path = media.safe(store.root, asset["path"])
            info = json.loads(asset["info"])
            stat = path.stat()
            if stat.st_size == info["bytes"] and (
                    (not verify and stat.st_mtime == info["created"]) or media.checksum(path)==info["sha256"]):
                return path
        except (OSError, ValueError):
            pass
        return None

    def describe(db, row, detail=False):
        data = {k:row[k] for k in ("id","source","category","scope","session","stamp","start","confirmed",
                                     "ended","lifecycle","review","state","error","version","created","ready")}
        meta = json.loads(row["meta"])
        data["meta"] = meta
        if admin() and row["scope"] in ("live","file"):
            data["deletion_block"] = demo_cleanup.operational_block(store,db,row)
        if meta.get("publication") == "ai_demo":
            data["review"] = "ai_detected"
        assets = []
        missing = False
        for a in db.execute("""SELECT a.* FROM assets a JOIN incidents i ON a.incident=i.id
                              WHERE incident=? AND """+visible_assets(), (row["id"],)):
            valid = validate(a, detail) is not None
            missing |= not valid
            info = json.loads(a["info"])
            if not detail:
                info = {}
            assets.append(dict(info, role=a["role"], valid=valid,
                url="/api/incidents/"+row["id"]+"/assets/"+a["role"] if valid else None))
        if missing:
            data.update(state="partial" if any(a["valid"] for a in assets) else "missing",
                        error="Asset missing or integrity check failed")
        data["assets"] = assets
        if detail:
            data["decisions"] = [dict(r) for r in db.execute(
                "SELECT * FROM decisions WHERE incident=? ORDER BY version", (row["id"],))] if admin() else []
            data["retry"] = bool(admin() and row["state"] in ("failed","partial") and db.execute(
                "SELECT 1 FROM observations WHERE incident=?", (row["id"],)).fetchone())
        return data

    @bp.get("")
    def index():
        filters, args = [access()], []
        for field in ("scope","source","category","review"):
            value = request.args.get(field)
            if value:
                if field == "review" and value == "ai_detected":
                    filters.append("json_extract(i.meta,'$.publication')='ai_demo'")
                    continue
                if field == "review" and value == "unknown":
                    filters.append("json_extract(i.meta,'$.publication') IS NOT 'ai_demo'")
                if field=="category":
                    value = category(value)
                filters.append("i."+field+"=?")
                args.append(value)
        for key, op in (("from",">="),("to","<=")):
            val = request.args.get(key)
            if val:
                try:
                    dt = datetime.fromisoformat(val)
                except ValueError:
                    abort(400)
                if key=="to" and len(val)<=16:
                    dt = dt.replace(second=59)
                filters.append("stamp "+op+" ?")
                args.append(dt.strftime("%Y-%m-%d %H:%M:%S"))
        page = max(1,request.args.get("page",1,type=int))
        limit = min(60,max(1,request.args.get("limit",12,type=int)))
        if page > 10000000:
            abort(400)
        order = "ASC" if request.args.get("sort")=="oldest" else "DESC"
        with store.db() as db:
            db.execute("BEGIN")
            if request.args.get("state"):
                # Reconcile on demand, including historical assets lost after migration.
                db.create_function("intact",2,lambda p,i: int(validate({"path":p,"info":i}) is not None))
                filters.append("""(SELECT CASE WHEN count(*)=0 OR sum(ok)=count(*) THEN i.state
                                 WHEN sum(ok)=0 THEN 'missing' ELSE 'partial' END
                                 FROM (SELECT intact(a.path,a.info) AS ok FROM assets a
                                       WHERE a.incident=i.id AND """+visible_assets()+"))=?")
                args.append(request.args["state"])
            where = " AND ".join(filters)
            total = db.execute("SELECT count(*) FROM incidents i WHERE "+where,args).fetchone()[0]
            count = db.execute("SELECT count(*) FROM incidents i JOIN assets a ON i.id=a.incident WHERE "
                               +visible_assets()+" AND "+where,args).fetchone()[0]
            rows = db.execute("SELECT * FROM incidents i WHERE "+where+
                  " ORDER BY stamp "+order+",created "+order+",id "+order+" LIMIT ? OFFSET ?",
                  (*args,limit,(page-1)*limit))
            results = [describe(db, row) for row in rows]
            sources = {r[0]:r[1] or r[0] for r in db.execute(
                "SELECT source,json_extract(meta,'$.camera_name') FROM incidents WHERE "+access()+" GROUP BY source")}
            direct = [r[0] for r in db.execute("""SELECT DISTINCT source FROM incidents WHERE
                       source LIKE 'file_%' AND json_extract(meta,'$.source_type')='file' AND """+access())]
        files = list(direct)
        for cfg in manager.list_cameras(include_uri=False):
            cid = cfg["id"]
            sources[cid] = cfg.get("name") or cid
            if cfg.get("source_type")=="file":
                files.append(cid)
        return jsonify(total=total,asset_count=count,items=results,page=page,limit=limit,
                       sources=sources,files=files,admin=admin(),
                       storage=store.storage_health() if admin() else None)

    @bp.get("/notifications")
    @auth.admin_required
    def notifications():
        previous = request.args.get("version")
        with store.notification_change:
            if previous == store.notification_version:
                store.notification_change.wait_for(lambda: previous != store.notification_version, timeout=3)
            version = store.notification_version
        if previous == version:
            return jsonify(version=version)
        with store.db() as db:
            alerts = db.execute("""SELECT id AS incident_id,source AS camera_id,category,stamp AS timestamp,
                    created,json_extract(meta,'$.camera_name') AS camera_name,
                    json_extract(meta,'$.confidence') AS confidence, count(*) OVER () AS total
                    FROM incidents WHERE scope='demo' AND json_extract(meta,'$.publication')='ai_demo'
                    AND json_extract(meta,'$.source_type')='file'
                    ORDER BY created DESC,id DESC LIMIT 30""").fetchall()
        return jsonify(version=version,total=alerts[0]["total"] if alerts else 0,
                       items=[dict(row) for row in alerts])

    @bp.get("/<uid>")
    def detail(uid):
        with store.db() as db:
            return jsonify(describe(db,lookup(db,uid),True))

    @bp.get("/<uid>/assets/<role>")
    def asset(uid,role):
        with store.db() as db:
            lookup(db,uid)
            a = db.execute("""SELECT a.* FROM assets a JOIN incidents i ON i.id=a.incident
                            WHERE incident=? AND role=? AND """+visible_assets(), (uid,role)).fetchone()
            if not a:
                abort(404)
            path = validate(a,True)
            if not path:
                return jsonify(error="Missing or damaged evidence"), 410
            return send_file(path,mimetype=json.loads(a["info"])["mime"],conditional=True)

    @bp.post("/demo/delete", defaults={"operational":False})
    @bp.post("/operational/delete", defaults={"operational":True})
    @auth.admin_required
    def remove_evidence(operational):
        body = request.get_json(silent=True)
        options = {}
        if not isinstance(body,dict):
            return jsonify(error="Confirmation required."),400
        if operational:
            reason = body.pop("reason",None)
            if not isinstance(reason,str) or not 1 <= len(reason.strip()) <= 500:
                return jsonify(error="Record the reason for operational deletion."),400
            options["reason"] = reason.strip()
        if not operational and body == {"confirm": "RESET DEMO"}:
            ids = None
        elif (not operational and set(body)=={"confirm","category"} and body["confirm"]=="DELETE CATEGORY"
              and body["category"] in ("garbage","trespassing","noparking")):
            ids = None
            options["category_filter"] = body["category"]
        elif (set(body) == {"confirm", "ids"}
              and body["confirm"] == ("DELETE OPERATIONAL" if operational else "DELETE DEMO") and isinstance(body["ids"], list)
              and 1 <= len(body["ids"]) <= 60
              and all(isinstance(i, str) and 0 < len(i) <= 128 for i in body["ids"])):
            ids = set(body["ids"])
        else:
            return jsonify(error="Confirm a valid selection and deletion scope."), 400
        if delete_demo is None:
            return jsonify(error="Demo deletion unavailable."), 503
        try:
            result = delete_demo(ids, g.current_user["username"], **options)
            if not operational and result.get("deleted"):
                store.notify_publication()
            return jsonify(result)
        except demo_cleanup.Conflict as exc:
            return jsonify(error=str(exc)), 409
        except (ValueError, OSError):
            return jsonify(error="Cannot safely update the evidence archive. Check storage and retry."), 503

    @bp.post("/<uid>/review")
    @auth.admin_required
    def review(uid):
        payload = request.get_json(silent=True)
        if not isinstance(payload,dict) or type(payload.get("version")) is not int or payload.get("review") not in (
                "pending","accepted","rejected","investigate"):
            return jsonify(error="Review decision and version required"), 400
        with store.db() as db:
            meta = json.loads(lookup(db,uid)["meta"])
            if meta.get("publication") == "ai_demo":
                return jsonify(error="Automatic demo detections have no manual disposition."),409
            if meta.get("review_id"):
                return jsonify(error="Use the disposal decision endpoint"), 409
        if not store.decide(uid,payload["review"],g.current_user["username"],payload["version"]):
            return jsonify(error="Review changed. Reopen the incident."),409
        return detail(uid)

    @bp.post("/<uid>/retry")
    @auth.admin_required
    def retry(uid):
        with store.db(True) as db:
            row = lookup(db,uid)
            if row["state"] not in ("partial","failed") or not db.execute(
                    "SELECT 1 FROM observations WHERE incident=?", (uid,)).fetchone():
                return jsonify(error="No staged frames available to retry"),409
            db.execute("UPDATE incidents SET state='pending',attempts=0,due=?,error=NULL WHERE id=?",
                       (time.time(),uid))
        store.kick()
        return jsonify(queued=True),202

    @bp.post("/sources/<cid>/new-session")
    @auth.admin_required
    def replay(cid):
        pipe = manager.get_pipeline(cid)
        if not pipe and cid.startswith("file_"):
            with store.db() as db:
                if db.execute("""SELECT 1 FROM incidents WHERE source=?
                              AND json_extract(meta,'$.source_type')='file'""",(cid,)).fetchone():
                    return jsonify(session=store.new_session(cid))
        if not pipe or pipe.config.get("source_type")!="file":
            abort(404)
        if pipe.mode != MODE_OFF:
            return jsonify(error="Stop this camera before starting a separate analysis."),409
        return jsonify(session=store.new_session(cid))

    @bp.get("/retention")
    @auth.admin_required
    def retention():
        # Archive review only. Never delete historical or active evidence automatically.
        with store.db() as db:
            due = [r[0] for r in db.execute("""SELECT id FROM incidents WHERE lifecycle='completed'
                   AND ready<? AND review='rejected' ORDER BY ready LIMIT 500""",
                   (time.time()-store.retention,))] if store.retention else []
        return jsonify(days=store.retention/86400, limit_bytes=store.limit, review_for_archive=due)

    app.register_blueprint(bp)
