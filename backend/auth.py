"""
auth.py — CivicGuard AI Authentication, RBAC, CSRF & Security Hardening
========================================================================
Provides:
  - SQLite-backed user store (config/users.db by default; override via
    CIVICGUARD_AUTH_DB for isolated sandbox testing)
  - Werkzeug scrypt password hashing (never stores or logs plaintext)
  - Server-side session revocation via per-user session_version
  - Rolling idle session timeout + permanent session lifetime
  - CSRF protection for all state-changing HTTP methods (header or form)
  - Progressive brute-force login lockout keyed by IP + username
  - Open-redirect-safe `next` parameter validation
  - Append-only authentication audit log (logs/auth_audit.log)
  - Security headers helper (strict CSP, X-Frame-Options, nosniff, etc.)
"""

from datetime import datetime, timezone
from functools import wraps
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlsplit

from flask import (
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .paths import CONFIG, ROOT

VALID_ROLES = ("admin", "operator")
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_db_lock = threading.Lock()
_audit_lock = threading.Lock()

# Endpoints whose background polling must NOT extend idle session activity
_NON_ACTIVITY_PATHS = {"/api/status", "/api/latest-event", "/api/events", "/api/source", "/video_feed", "/api/wall/status", "/api/wall/visibility"}


def _is_non_activity_path(path: str) -> bool:
    if path in _NON_ACTIVITY_PATHS:
        return True
    if path.startswith("/video_feed/"):
        return True
    if path == "/api/incidents/notifications":
        return True
    if path.startswith("/api/cameras/") and path.endswith(("/snapshot.jpg","/playback.json")):
        return True
    return False


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _load_dotenv_into_environ(dotenv_path: str = str(ROOT / ".env")) -> None:
    """Reads simple KEY=VALUE lines from .env if present, without overwriting
    already-set environment variables."""
    if not os.path.isfile(dotenv_path):
        return
    try:
        with open(dotenv_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except OSError:
        pass


def get_auth_db_path() -> str:
    return os.environ.get("CIVICGUARD_AUTH_DB", os.path.join(CONFIG, "users.db"))


def get_auth_log_path() -> str:
    return os.environ.get("CIVICGUARD_AUTH_LOG", os.path.join(ROOT, "logs", "auth_audit.log"))


def get_secret_key_file_path() -> str:
    return os.environ.get("CIVICGUARD_SECRET_KEY_FILE", os.path.join(CONFIG, ".secret_key"))


def load_or_create_secret_key() -> str:
    """Loads SECRET_KEY from environment or .env; otherwise creates and persists
    a cryptographically random secret outside git."""
    _load_dotenv_into_environ()
    env_key = os.environ.get("CIVICGUARD_SECRET_KEY") or os.environ.get("SECRET_KEY")
    if env_key and len(env_key.strip()) >= 16:
        return env_key.strip()

    key_file = get_secret_key_file_path()
    try:
        if os.path.isfile(key_file):
            with open(key_file, "r", encoding="utf-8") as fh:
                stored = fh.read().strip()
                if len(stored) >= 16:
                    return stored
    except OSError:
        pass

    generated = secrets.token_urlsafe(48)
    try:
        os.makedirs(os.path.dirname(key_file) or ".", exist_ok=True)
        with open(key_file, "w", encoding="utf-8") as fh:
            fh.write(generated)
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
    except OSError as exc:
        print(f"[WARN] Could not persist generated secret key to {key_file}: {exc}")
    return generated


def _get_conn() -> sqlite3.Connection:
    db_path = get_auth_db_path()
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_auth_db() -> None:
    """Initializes the SQLite auth schema if it does not yet exist."""
    with _db_lock:
        conn = _get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin', 'operator')),
                    is_active INTEGER NOT NULL DEFAULT 1,
                    session_version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS login_attempts (
                    attempt_key TEXT PRIMARY KEY,
                    failures INTEGER NOT NULL DEFAULT 0,
                    first_failure_at REAL NOT NULL,
                    locked_until REAL NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS user_wall_preferences (
                    user_id INTEGER PRIMARY KEY,
                    layout TEXT NOT NULL DEFAULT '3x2',
                    slots_json TEXT NOT NULL DEFAULT '[]',
                    monitored_camera_id TEXT NOT NULL DEFAULT '',
                    auto_focus INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
        finally:
            conn.close()


def normalize_username(username: str) -> str:
    return str(username or "").strip().lower()


def validate_username(username: str):
    norm = normalize_username(username)
    if not USERNAME_RE.match(norm):
        return None, "Username must be 3-32 characters (lowercase letters, digits, _, ., -)."
    return norm, None


def validate_password(password: str):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    return None


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def log_auth_event(event: str, username: str = "-", ip: str = None, role: str = "-", detail: str = "") -> None:
    """Appends an authentication/security event to logs/auth_audit.log. Never logs passwords."""
    ts = _utc_now_str()
    client_ip = ip if ip is not None else _safe_request_ip()
    safe_user = str(username or "-").replace("\n", " ").replace("\r", " ")
    safe_detail = str(detail or "").replace("\n", " ").replace("\r", " ")
    line = f"[{ts}] {event} | user={safe_user} | role={role} | ip={client_ip}"
    if safe_detail:
        line += f" | {safe_detail}"
    log_path = get_auth_log_path()
    with _audit_lock:
        try:
            os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError as exc:
            print(f"[WARN] Failed to write auth audit log {log_path}: {exc}")


def _safe_request_ip() -> str:
    try:
        return _client_ip()
    except RuntimeError:
        return "cli"


# ============================================================
# USER CRUD HELPERS
# ============================================================

def create_user(username: str, password: str, role: str = "operator"):
    init_auth_db()
    norm_user, err = validate_username(username)
    if err:
        return None, err
    pw_err = validate_password(password)
    if pw_err:
        return None, pw_err
    role_norm = str(role or "").strip().lower()
    if role_norm not in VALID_ROLES:
        return None, f"Invalid role '{role}'. Must be 'admin' or 'operator'."

    pw_hash = generate_password_hash(password, method="scrypt")
    created_at = _utc_now_str()
    with _db_lock:
        conn = _get_conn()
        try:
            cur = conn.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, session_version, created_at)
                VALUES (?, ?, ?, 1, 1, ?)
                """,
                (norm_user, pw_hash, role_norm, created_at),
            )
            conn.commit()
            user_id = cur.lastrowid
        except sqlite3.IntegrityError:
            return None, f"User '{norm_user}' already exists."
        finally:
            conn.close()

    log_auth_event("USER_CREATED", username=norm_user, role=role_norm)
    return get_user_by_id(user_id), None


def get_user_by_id(user_id: int):
    if user_id is None:
        return None
    init_auth_db()
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                "SELECT id, username, role, is_active, session_version, created_at, last_login_at FROM users WHERE id = ?",
                (int(user_id),),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def get_user_by_username(username: str):
    norm = normalize_username(username)
    if not norm:
        return None
    init_auth_db()
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                "SELECT id, username, role, is_active, session_version, created_at, last_login_at FROM users WHERE username = ?",
                (norm,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def list_users():
    init_auth_db()
    now = time.time()
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute(
                "SELECT id, username, role, is_active, session_version, created_at, last_login_at FROM users ORDER BY id ASC"
            ).fetchall()
            locks = conn.execute(
                "SELECT attempt_key, locked_until, failures FROM login_attempts WHERE locked_until > ?",
                (now,),
            ).fetchall()
        finally:
            conn.close()

    locked_users = set()
    for lrow in locks:
        key = lrow["attempt_key"]
        if key.startswith("pair:"):
            parts = key.split(":", 2)
            if len(parts) == 3:
                locked_users.add(parts[2])

    result = []
    for r in rows:
        item = dict(r)
        item["is_locked"] = item["username"] in locked_users
        result.append(item)
    return result


def count_active_admins() -> int:
    init_auth_db()
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND is_active = 1"
            ).fetchone()
            return int(row["cnt"]) if row else 0
        finally:
            conn.close()


def update_user_password(user_id: int, new_password: str, actor: str = None):
    pw_err = validate_password(new_password)
    if pw_err:
        return False, pw_err
    pw_hash = generate_password_hash(new_password, method="scrypt")
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT username, role FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if not row:
                return False, "User not found."
            conn.execute(
                "UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
                (pw_hash, int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()
    log_auth_event("PASSWORD_CHANGED", username=row["username"], role=row["role"], detail=f"by={actor or row['username']}")
    return True, None


def verify_user_password(user_id: int, password: str) -> bool:
    init_auth_db()
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if not row:
                return False
            return check_password_hash(row["password_hash"], password or "")
        finally:
            conn.close()


def set_user_active(user_id: int, active: bool, actor_id: int = None):
    if actor_id is not None and int(user_id) == int(actor_id) and not active:
        return False, "You cannot disable your own active account."
    user = get_user_by_id(user_id)
    if not user:
        return False, "User not found."
    if not active and user["role"] == "admin" and user["is_active"] and count_active_admins() <= 1:
        return False, "Cannot disable the last active administrator."
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                "UPDATE users SET is_active = ?, session_version = session_version + 1 WHERE id = ?",
                (1 if active else 0, int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()
    log_auth_event("USER_UPDATED", username=user["username"], role=user["role"], detail=f"is_active={active}")
    return True, None


def set_user_role(user_id: int, new_role: str, actor_id: int = None):
    role_norm = str(new_role or "").strip().lower()
    if role_norm not in VALID_ROLES:
        return False, "Invalid role."
    if actor_id is not None and int(user_id) == int(actor_id) and role_norm != "admin":
        return False, "You cannot demote your own administrator account."
    user = get_user_by_id(user_id)
    if not user:
        return False, "User not found."
    if user["role"] == "admin" and role_norm != "admin" and user["is_active"] and count_active_admins() <= 1:
        return False, "Cannot demote the last active administrator."
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                "UPDATE users SET role = ?, session_version = session_version + 1 WHERE id = ?",
                (role_norm, int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()
    log_auth_event("USER_UPDATED", username=user["username"], role=role_norm, detail="role_changed")
    return True, None


def unlock_user_attempts(username: str) -> None:
    norm = normalize_username(username)
    if not norm:
        return
    init_auth_db()
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM login_attempts WHERE attempt_key LIKE ?", (f"pair:%:{norm}",))
            conn.commit()
        finally:
            conn.close()
    log_auth_event("ACCOUNT_UNLOCKED", username=norm)


# ============================================================
# BRUTE-FORCE RATE LIMITING & AUTHENTICATION
# ============================================================

def _lock_duration_for_pair(failures: int) -> int:
    if failures >= 10:
        return 900
    if failures >= 8:
        return 300
    if failures >= 5:
        return 60
    return 0


def _lock_duration_for_ip(failures: int) -> int:
    if failures >= 15:
        return 120
    return 0


def _check_locked(conn: sqlite3.Connection, keys, now: float) -> int:
    max_remaining = 0
    for key in keys:
        row = conn.execute(
            "SELECT locked_until FROM login_attempts WHERE attempt_key = ?", (key,)
        ).fetchone()
        if row and row["locked_until"] > now:
            rem = int(row["locked_until"] - now) + 1
            if rem > max_remaining:
                max_remaining = rem
    return max_remaining


def _record_failure(conn: sqlite3.Connection, key: str, now: float, duration_fn) -> None:
    row = conn.execute(
        "SELECT failures, first_failure_at, locked_until FROM login_attempts WHERE attempt_key = ?",
        (key,),
    ).fetchone()
    window = 900.0
    if row and (now - row["first_failure_at"]) <= window:
        failures = int(row["failures"]) + 1
        first_at = float(row["first_failure_at"])
    else:
        failures = 1
        first_at = now
    lock_secs = duration_fn(failures)
    locked_until = max(float(row["locked_until"]) if row else 0.0, now + lock_secs if lock_secs else 0.0)
    conn.execute(
        """
        INSERT INTO login_attempts (attempt_key, failures, first_failure_at, locked_until)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(attempt_key) DO UPDATE SET
            failures = excluded.failures,
            first_failure_at = excluded.first_failure_at,
            locked_until = excluded.locked_until
        """,
        (key, failures, first_at, locked_until),
    )


def authenticate_user(username: str, password: str, ip: str = None):
    """Verifies credentials with progressive lockout.
    Returns (user_dict, error_message, status_code)."""
    init_auth_db()
    norm = normalize_username(username)
    client_ip = ip or _safe_request_ip()
    ip_key = f"ip:{client_ip}"
    pair_key = f"pair:{client_ip}:{norm}"
    now = time.time()

    with _db_lock:
        conn = _get_conn()
        try:
            remaining = _check_locked(conn, (ip_key, pair_key), now)
            if remaining > 0:
                log_auth_event("LOGIN_LOCKED", username=norm or "-", ip=client_ip, detail=f"retry_after={remaining}s")
                return None, f"Too many failed login attempts. Try again in {remaining} seconds.", 429

            row = None
            if norm:
                row = conn.execute(
                    "SELECT id, username, password_hash, role, is_active, session_version FROM users WHERE username = ?",
                    (norm,),
                ).fetchone()

            # Always run a hash check even if user not found to reduce timing signal
            valid_pw = False
            if row:
                valid_pw = check_password_hash(row["password_hash"], password or "")
            else:
                check_password_hash(
                    "scrypt:32768:8:1$dummySaltCivicGuard$00000000000000000000000000000000",
                    password or "",
                )

            if not row or not valid_pw or not row["is_active"]:
                _record_failure(conn, ip_key, now, _lock_duration_for_ip)
                if norm:
                    _record_failure(conn, pair_key, now, _lock_duration_for_pair)
                conn.commit()
                reason = "inactive" if (row and valid_pw and not row["is_active"]) else "invalid_credentials"
                log_auth_event("LOGIN_FAILED", username=norm or "-", ip=client_ip, detail=reason)
                return None, "Invalid username or password.", 401

            # Success: clear counters & update last_login_at
            conn.execute("DELETE FROM login_attempts WHERE attempt_key IN (?, ?)", (ip_key, pair_key))
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (_utc_now_str(), row["id"]),
            )
            conn.commit()
            user = {
                "id": row["id"],
                "username": row["username"],
                "role": row["role"],
                "is_active": row["is_active"],
                "session_version": row["session_version"],
            }
        finally:
            conn.close()

    log_auth_event("LOGIN_SUCCESS", username=user["username"], ip=client_ip, role=user["role"])
    return user, None, 200


# ============================================================
# SESSION, CSRF & REDIRECT HELPERS
# ============================================================

def login_user_session(user: dict) -> None:
    """Rotates session cleanly on login to prevent session fixation."""
    session.clear()
    session.permanent = True
    session["user_id"] = int(user["id"])
    session["username"] = user["username"]
    session["role"] = user["role"]
    session["session_version"] = int(user["session_version"])
    session["last_activity"] = time.time()
    session["_csrf_token"] = secrets.token_urlsafe(32)


def logout_user_session() -> None:
    user = getattr(g, "current_user", None)
    if user:
        with _db_lock:
            conn = _get_conn()
            try:
                conn.execute(
                    "UPDATE users SET session_version = session_version + 1 WHERE id = ?",
                    (int(user["id"]),),
                )
                conn.commit()
            finally:
                conn.close()
        log_auth_event("LOGOUT", username=user["username"], role=user["role"])
    session.clear()


def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def get_current_user():
    return getattr(g, "current_user", None)


def is_safe_next_url(target: str) -> str:
    """Validates `next` redirect parameter against open redirects.
    Allows only relative same-origin paths starting with a single '/'."""
    if not target or not isinstance(target, str):
        return "/"
    cleaned = target.strip()
    if "\\" in cleaned or cleaned.startswith("//") or any(ord(c) < 32 for c in cleaned):
        return "/"
    parsed = urlsplit(cleaned)
    if parsed.scheme or parsed.netloc:
        return "/"
    if not parsed.path.startswith("/"):
        return "/"
    return cleaned


def wants_json_response() -> bool:
    if request.path.startswith("/api/"):
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    if request.is_json:
        return True
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return best == "application/json" and (
        request.accept_mimetypes["application/json"] > request.accept_mimetypes["text/html"]
    )


def _idle_timeout_seconds() -> int:
    try:
        mins = float(os.environ.get("CIVICGUARD_IDLE_TIMEOUT_MIN", "30"))
        return max(60, int(mins * 60))
    except ValueError:
        return 1800


def _verify_csrf() -> bool:
    expected = session.get("_csrf_token") or ""
    provided = request.headers.get("X-CSRFToken") or request.form.get("csrf_token") or ""
    if not expected or not provided:
        return False
    return hmac.compare_digest(str(expected), str(provided))


def get_user_wall_preferences(user_id: int) -> dict:
    """Loads per-user camera wall preferences (layout, 6 tile slots, monitored camera, auto_focus)."""
    import json
    init_auth_db()
    default_prefs = {
        "layout": "3x2",
        "slots": [],
        "monitored_camera_id": "",
        "auto_focus": True,
    }
    if not user_id:
        return default_prefs
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute(
                "SELECT layout, slots_json, monitored_camera_id, auto_focus FROM user_wall_preferences WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
            if not row:
                return default_prefs
            try:
                slots = json.loads(row["slots_json"] or "[]")
                if not isinstance(slots, list):
                    slots = []
            except Exception:
                slots = []
            layout = row["layout"] if row["layout"] in ("3x2", "2x2", "1x1", "spotlight") else "3x2"
            return {
                "layout": layout,
                "slots": [str(s or "") for s in slots[:6]],
                "monitored_camera_id": str(row["monitored_camera_id"] or ""),
                "auto_focus": bool(row["auto_focus"]),
            }
        finally:
            conn.close()


def save_user_wall_preferences(user_id: int, layout: str = None, slots: list = None,
                               monitored_camera_id: str = None, auto_focus=None) -> dict:
    """Persists per-user wall layout and tile assignments in SQLite."""
    import json
    if not user_id:
        return get_user_wall_preferences(0)
    current = get_user_wall_preferences(user_id)
    new_layout = layout if layout in ("3x2", "2x2", "1x1", "spotlight") else current["layout"]
    if isinstance(slots, list):
        new_slots = [str(s or "") for s in slots[:6]]
    else:
        new_slots = current["slots"]
    new_mon = str(monitored_camera_id) if monitored_camera_id is not None else current["monitored_camera_id"]
    new_af = bool(auto_focus) if auto_focus is not None else current["auto_focus"]
    now_str = _utc_now_str()

    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                """
                INSERT INTO user_wall_preferences (user_id, layout, slots_json, monitored_camera_id, auto_focus, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    layout = excluded.layout,
                    slots_json = excluded.slots_json,
                    monitored_camera_id = excluded.monitored_camera_id,
                    auto_focus = excluded.auto_focus,
                    updated_at = excluded.updated_at
                """,
                (int(user_id), new_layout, json.dumps(new_slots), new_mon, 1 if new_af else 0, now_str),
            )
            conn.commit()
        finally:
            conn.close()
    return {
        "layout": new_layout,
        "slots": new_slots,
        "monitored_camera_id": new_mon,
        "auto_focus": new_af,
    }


def _load_session_user():
    uid = session.get("user_id")
    if not uid:
        return None
    last_act = session.get("last_activity")
    now = time.time()
    if not isinstance(last_act, (int, float)) or (now - float(last_act)) > _idle_timeout_seconds():
        session.clear()
        return None
    user = get_user_by_id(uid)
    if not user or not user["is_active"]:
        session.clear()
        return None
    if int(user["session_version"]) != int(session.get("session_version", -1)):
        session.clear()
        return None
    if not _is_non_activity_path(request.path):
        session["last_activity"] = now
    return user


# ============================================================
# DECORATORS
# ============================================================

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if getattr(g, "current_user", None) is None:
            return _unauthenticated_response()
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = getattr(g, "current_user", None)
        if user is None:
            return _unauthenticated_response()
        if user.get("role") != "admin":
            log_auth_event("ACCESS_DENIED", username=user.get("username", "-"), role=user.get("role", "-"), detail=f"path={request.path}")
            if wants_json_response():
                return jsonify({"ok": False, "error": "Administrator privileges required."}), 403
            return render_template("errors/403.html"), 403
        return fn(*args, **kwargs)
    return wrapper


def _unauthenticated_response():
    if wants_json_response():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    if request.path == "/video_feed" or request.path.startswith("/video_feed/") or request.path.startswith("/evidence/"):
        return render_template("errors/401.html"), 401
    next_path = request.full_path.rstrip("?") if request.query_string else request.path
    safe_next = is_safe_next_url(next_path)
    target = url_for("login", next=safe_next) if safe_next != "/" else url_for("login")
    return redirect(target)


# ============================================================
# FLASK INTEGRATION
# ============================================================

def configure_security(app) -> None:
    """Configures Flask secret key, hardened cookies, CSRF/auth hooks, and
    security response headers."""
    init_auth_db()
    app.secret_key = load_or_create_secret_key()

    cookie_secure = os.environ.get("CIVICGUARD_COOKIE_SECURE", "").lower() in ("1", "true", "yes", "on")
    lifetime_hours = int(os.environ.get("CIVICGUARD_SESSION_LIFETIME_HOURS", "8"))

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cookie_secure,
        SESSION_COOKIE_NAME="civicguard_session",
        PERMANENT_SESSION_LIFETIME=lifetime_hours * 3600,
        SESSION_REFRESH_EACH_REQUEST=False,
    )

    @app.context_processor
    def _inject_security_context():
        return {
            "csrf_token": get_csrf_token,
            "current_user": get_current_user(),
        }

    @app.before_request
    def _global_security_gate():
        g.current_user = _load_session_user()

        # CSRF check on all state-changing HTTP methods
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not _verify_csrf():
                user = g.current_user or {}
                log_auth_event(
                    "CSRF_REJECTED",
                    username=user.get("username", "-"),
                    role=user.get("role", "-"),
                    detail=f"path={request.path}",
                )
                if wants_json_response():
                    return jsonify({"ok": False, "error": "CSRF token missing or invalid."}), 403
                return render_template("errors/403.html", error_message="Security check failed (invalid or expired CSRF token). Refresh and try again."), 403

        # Exempt static assets and login page from authentication gate
        if request.endpoint == "static" or request.path == "/login":
            return None

        if g.current_user is None:
            return _unauthenticated_response()
        return None

    @app.after_request
    def _apply_security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response
