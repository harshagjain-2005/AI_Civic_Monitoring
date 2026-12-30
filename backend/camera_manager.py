"""
camera_manager.py — Multi-Camera Registry, Security Validation & Isolated Workers
================================================================================
Manages CivicGuard AI's registered cameras, per-camera preview vs AI pipelines,
strict AI concurrency budget (MAX_ANALYZED_CAMERAS), isolated per-camera
ByteTrack/detection contexts, and thread-safe resource lifecycle.
"""

from collections import deque
from datetime import datetime
import ipaddress
import json
import os
import re
import socket
import tempfile
import threading
import time
from urllib.parse import urlsplit, urlunsplit

import cv2
import numpy as np

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

from .paths import ROOT
from .demo_playback import DemoPlayback
from .video_source import (
    SOURCE_FILE,
    SOURCE_STREAM,
    SOURCE_WEBCAM,
    make_video_source,
)

CAMERA_ID_RE = re.compile(r"^[a-z0-9_-]{2,48}$")
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
ALLOWED_STREAM_SCHEMES = {"http", "https", "rtsp", "rtsps"}

MODE_OFF = "off"
MODE_PREVIEW = "preview"
MODE_AI = "ai_active"


def atomic_json_write(filepath: str, data, indent: int = 2) -> None:
    """Atomically writes JSON using a temp file + os.replace."""
    parent = os.path.dirname(filepath) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=indent)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, filepath)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def get_videos_dir() -> str:
    """Returns the canonical videos directory (overrideable in tests via env)."""
    return os.environ.get("CIVICGUARD_VIDEOS_DIR", str(ROOT / "videos"))


def sanitize_stream_url(url: str) -> str:
    """Strips any embedded username:password credentials from a stream URL."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if parts.username is not None or parts.password is not None:
            host = parts.hostname or ""
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            port = f":{parts.port}" if parts.port else ""
            clean_netloc = f"{host}{port}"
            return urlunsplit((parts.scheme, clean_netloc, parts.path, parts.query, parts.fragment))
        return raw
    except Exception:
        return raw


def _is_disallowed_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_stream_url(url: str):
    """Validates stream URL scheme and guards against obvious SSRF/internal targets.
    Returns (sanitized_url, error_message_or_None)."""
    raw = str(url or "").strip()
    if not raw or len(raw) > 1024:
        return None, "Stream URL is required and must be under 1024 characters."
    if any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return None, "Stream URL contains invalid control or whitespace characters."

    try:
        parsed = urlsplit(raw)
    except Exception:
        return None, "Malformed stream URL."

    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_STREAM_SCHEMES:
        return None, "Invalid stream URL scheme. Use http(s):// or rtsp(s)://."

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return None, "Stream URL must specify a valid hostname."

    allow_private = os.environ.get("CIVICGUARD_ALLOW_PRIVATE_STREAMS", "").lower() in (
        "1", "true", "yes", "on"
    )
    if not allow_private:
        if hostname in {"localhost", "ip6-localhost"} or hostname.endswith(".local") or hostname.endswith(".internal"):
            return None, "Internal or loopback stream hosts are blocked for security."
        try:
            ip_obj = ipaddress.ip_address(hostname.strip("[]"))
            if _is_disallowed_ip(ip_obj):
                return None, "Private, loopback, or link-local IP addresses are blocked for streams."
        except ValueError:
            # Hostname is not a raw IP literal — resolve best-effort without breaking offline configs
            try:
                infos = socket.getaddrinfo(hostname, parsed.port or (443 if scheme in ("https", "rtsps") else 80))
                for info in infos:
                    ip_str = info[4][0].split("%")[0]
                    ip_obj = ipaddress.ip_address(ip_str)
                    if _is_disallowed_ip(ip_obj):
                        return None, "Stream hostname resolves to a private or loopback IP address."
            except socket.gaierror:
                pass
            except Exception:
                pass

    return sanitize_stream_url(raw), None


def validate_video_file_path(raw_path: str):
    """Enforces confinement inside the allowed videos/ root with no path traversal.
    Returns (canonical_rel_uri, resolved_abs_path, error_message_or_None)."""
    raw = str(raw_path or "").strip()
    if not raw:
        return None, None, "Please specify a video filename or path inside videos/."
    if "\x00" in raw or any(ord(c) < 32 for c in raw):
        return None, None, "Invalid characters in video file path."

    videos_root = os.path.realpath(get_videos_dir())
    os.makedirs(videos_root, exist_ok=True)

    normalized_in = raw.replace("\\", "/").lstrip("/")
    if normalized_in.lower().startswith("videos/"):
        rel_candidate = normalized_in[len("videos/"):]
    else:
        rel_candidate = normalized_in

    # Reject explicit traversal segments or Windows drive prefixes
    if ":" in rel_candidate or rel_candidate.startswith("//"):
        return None, None, "Video files must reside inside the videos/ folder."
    parts = [p for p in rel_candidate.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None, None, "Invalid path or directory traversal is not permitted."

    joined = os.path.join(videos_root, *parts)
    resolved = os.path.realpath(joined)
    try:
        common = os.path.commonpath([videos_root, resolved])
    except ValueError:
        return None, None, "Video path must stay inside the videos/ directory."

    if common != videos_root or resolved == videos_root:
        return None, None, "Video path must resolve inside the videos/ directory."

    _, ext = os.path.splitext(resolved)
    if ext.lower() not in ALLOWED_VIDEO_EXTENSIONS:
        allowed_txt = ", ".join(sorted(ALLOWED_VIDEO_EXTENSIONS))
        return None, None, f"Unsupported video extension. Allowed: {allowed_txt}"

    rel_display = "videos/" + "/".join(parts)
    return rel_display, resolved, None


def validate_camera_payload(data: dict, partial: bool = False):
    """Validates camera registry create/update payloads.
    Returns (cleaned_dict, error_message_or_None)."""
    if not isinstance(data, dict):
        return None, "Invalid camera configuration payload."

    cleaned = {}
    if not partial or "id" in data:
        cam_id = str(data.get("id", "")).strip().lower()
        if not cam_id:
            base = re.sub(r"[^a-z0-9_-]+", "_", str(data.get("name", "cam")).strip().lower()).strip("_")
            cam_id = (base or "cam")[:36]
        if not CAMERA_ID_RE.match(cam_id):
            return None, "Camera ID must be 2-48 lowercase letters, digits, '-' or '_'."
        cleaned["id"] = cam_id

    if not partial or "name" in data:
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 80:
            return None, "Camera name is required (1-80 characters)."
        cleaned["name"] = name

    if not partial or "location" in data:
        cleaned["location"] = str(data.get("location", "")).strip()[:80]
    if not partial or "country" in data:
        cleaned["country"] = str(data.get("country", "")).strip()[:16]
    if not partial or "agency" in data:
        cleaned["agency"] = str(data.get("agency", "")).strip()[:120]
    if not partial or "attribution" in data:
        cleaned["attribution"] = str(data.get("attribution", "")).strip()[:120]
    if not partial or "public_notice" in data:
        cleaned["public_notice"] = str(data.get("public_notice", "Public CCTV, availability not guaranteed")).strip()[:160]
    if not partial or "is_demo_footage" in data:
        cleaned["is_demo_footage"] = bool(data.get("is_demo_footage", False))

    if not partial or "notes" in data:
        cleaned["notes"] = str(data.get("notes", "")).strip()[:240]

    if not partial or "enabled" in data:
        cleaned["enabled"] = bool(data.get("enabled", True))

    if not partial or "fps_cap" in data:
        raw_fps = data.get("fps_cap", 10)
        try:
            fps_cap = int(raw_fps if raw_fps not in ("", None) else 10)
            if fps_cap < 0 or fps_cap > 120:
                raise ValueError
        except (TypeError, ValueError):
            return None, "FPS cap must be an integer between 0 and 120."
        cleaned["fps_cap"] = fps_cap

    if not partial or "source_type" in data or "source_uri" in data:
        src_type = str(data.get("source_type", SOURCE_FILE)).strip().lower()
        if src_type not in (SOURCE_WEBCAM, SOURCE_FILE, SOURCE_STREAM):
            return None, "source_type must be 'webcam', 'file', or 'stream'."
        raw_uri = data.get("source_uri", "")
        if src_type == SOURCE_WEBCAM:
            try:
                idx = int(str(raw_uri if str(raw_uri).strip() != "" else "0").strip())
                if idx < 0 or idx > 10:
                    raise ValueError
            except ValueError:
                return None, "Webcam device index must be an integer from 0 to 10."
            cleaned["source_type"] = SOURCE_WEBCAM
            cleaned["source_uri"] = str(idx)
        elif src_type == SOURCE_FILE:
            rel_uri, _, err = validate_video_file_path(str(raw_uri or ""))
            if err:
                return None, err
            cleaned["source_type"] = SOURCE_FILE
            cleaned["source_uri"] = rel_uri
        else:
            safe_url, err = validate_stream_url(str(raw_uri or ""))
            if err:
                return None, err
            cleaned["source_type"] = SOURCE_STREAM
            cleaned["source_uri"] = safe_url

    return cleaned, None


def default_six_cameras() -> list:
    return [
        {
            "id": "cam_id_jogja_margo",
            "name": "Margo Utomo — Gowongan Lor",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Jogja Smart Service (Diskominfo Kota Yogyakarta)",
            "attribution": "Public HLS CCTV — Kota Yogyakarta",
            "public_notice": "Public municipal street CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/margo-utomo/Gowongan-Lor.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 25fps urban street/crossing with sidewalks, pedestrians, and parked scooters.",
        },
        {
            "id": "cam_id_jogja_teteg",
            "name": "Margo Utomo — Utara Teteg",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Jogja Smart Service (Diskominfo Kota Yogyakarta)",
            "attribution": "Public HLS CCTV — Kota Yogyakarta",
            "public_notice": "Public municipal street CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/margo-utomo/Wisma-Ratih.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 25fps wide pedestrian sidewalk, curbside lane, scooters, and cars.",
        },
        {
            "id": "cam_id_jogja_wirosaban",
            "name": "Yogyakarta — Simpang Wirosaban",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Dinas Perhubungan Kota Yogyakarta (ATCS)",
            "attribution": "Public HLS CCTV — Dishub Yogyakarta",
            "public_notice": "Public municipal street CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/atcs/ATCS_Simpang_Wirosaban_View_Utara.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 25fps commercial shopfronts, sidewalks, pedestrians, and curbside scooters.",
        },
        {
            "id": "cam_id_jogja_terban",
            "name": "Yogyakarta — Simpang Terban",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Dinas Perhubungan Kota Yogyakarta (ATCS)",
            "attribution": "Public HLS CCTV — Dishub Yogyakarta",
            "public_notice": "Public municipal street CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/atcs/ATCS_Simpang_Terban_View_Utara.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 25fps urban street intersection with sidewalks, parked cars, and scooters.",
        },
        {
            "id": "cam_id_jogja_kemantren",
            "name": "Yogyakarta — Pendopo Kemantren",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Jogja Smart Service (Diskominfo Kota Yogyakarta)",
            "attribution": "Public HLS CCTV — Kota Yogyakarta",
            "public_notice": "Public municipal courtyard & street CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/kecamatan/KemMJ-PendopoKemantren.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 25fps gated municipal courtyard plaza and roadside parking zone.",
        },
        {
            "id": "cam_id_jogja_gajahwong",
            "name": "Yogyakarta — Gajah Wong Edu Park",
            "location": "Yogyakarta, Indonesia",
            "country": "ID",
            "agency": "Jogja Smart Service (Diskominfo Kota Yogyakarta)",
            "attribution": "Public HLS CCTV — Kota Yogyakarta",
            "public_notice": "Public municipal park CCTV, availability not guaranteed",
            "is_demo_footage": False,
            "source_type": SOURCE_STREAM,
            "source_uri": "https://cctvjss.jogjakota.go.id/rthp/rthp_gajahwong_edupark_2.stream/playlist.m3u8",
            "fps_cap": 10,
            "enabled": True,
            "notes": "Verified 1280x720 H.264 @ 20fps public pedestrian park/plaza ideal for trespassing & littering.",
        },
    ]


class CameraPipeline:
    """Isolated runtime worker and per-camera CV context for one registered camera."""

    def __init__(self, camera_cfg: dict, manager: "CameraManager"):
        self.camera_id = camera_cfg["id"]
        self.config = dict(camera_cfg)
        self.manager = manager

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker_gen = 0
        self._thread = None
        self._video_source = None

        # One pending live frame or one acknowledged file frame per AI worker.
        self._ai_lock = threading.Lock()
        self._ai_stop_event = threading.Event()
        self._ai_frame_event = threading.Event()
        self._ai_thread = None
        self._ai_pending_frame = None
        self._ai_pending_ts = None
        self._ai_completed = None
        self._ai_failure = None
        self._ai_calls = 0
        self._ai_ticks = deque(maxlen=120)
        self._file_start_ack = None

        self.mode = MODE_OFF          # off | preview | ai_active
        self.status = "OFFLINE"       # OFFLINE | CONNECTING | LIVE | RECONNECTING | ERROR | VIDEO_MISSING
        self.status_detail = ""
        self.width = None
        self.height = None
        self.actual_fps = None
        self.inference_ms = None
        self.frame_timestamp = None
        self.frame_seq = 0
        self.reconnect_count = 0
        self.active_tracks_count = 0
        self.last_error = ""
        self.last_event = None
        self.last_violation_ts = 0.0

        self._latest_raw_frame = None
        self.playback = None
        self._snapshot_overlay = None
        self._latest_jpeg = None          # full or standard JPEG
        self._latest_thumb_jpeg = None    # <=640px wall snapshot JPEG

        # Isolated CV / ByteTrack state (Phase 1 + Phase 2 multi-AI isolation)
        self.cv_ctx = self._new_context()

    def _new_context(self):
        return {
            "camera_id": self.camera_id,
            "camera_name": self.config.get("name", self.camera_id),
            "garbage_tracks": {},
            "trespass_tracks": {},
            "nopark_tracks": {},
            "last_garbage_save": 0.0,
            "last_trespass_save": 0.0,
            "last_nopark_save": 0.0,
            "garbage_model": None,
            "coco_model": None,
            "zones": None,
            "recent_verified": {},
            "static_litter": {},
            "video_ts_sec": None,
            "latest_overlays": None,
            "ai_tick": 0,
            "last_inference_ms": 0.0,
        }

    def update_config(self, camera_cfg: dict) -> None:
        with self._lock:
            self.config = dict(camera_cfg)
            self.cv_ctx["camera_name"] = self.config.get("name", self.camera_id)

    def reset_cv_state(self, *, file_loop=False) -> None:
        with self._lock:
            if not file_loop:
                if self.playback:
                    self.playback.reset()
                self._snapshot_overlay = None
                self._ai_completed = self._ai_failure = None
                self._ai_ticks.clear()
                self.cv_ctx["disposal_drops"] = 0
            self.cv_ctx["disposal_epoch"] = self.cv_ctx.get("disposal_epoch", 0) + 1
            self.cv_ctx.pop("disposal_stream", None)
            self.cv_ctx["garbage_tracks"].clear()
            self.cv_ctx["trespass_tracks"].clear()
            self.cv_ctx["nopark_tracks"].clear()
            self.cv_ctx["last_garbage_save"] = 0.0
            self.cv_ctx["last_trespass_save"] = 0.0
            self.cv_ctx["last_nopark_save"] = 0.0
            self.cv_ctx["recent_verified"] = {}
            self.cv_ctx["static_litter"] = {}
            self.cv_ctx["video_ts_sec"] = None
            self.cv_ctx["latest_overlays"] = None
            self.cv_ctx["ai_tick"] = 0
            self.cv_ctx["last_inference_ms"] = 0.0

    def _resolve_source_uri(self):
        src_type = self.config.get("source_type", SOURCE_FILE)
        uri = self.config.get("source_uri", "")
        if src_type == SOURCE_WEBCAM:
            try:
                return int(uri), None
            except (TypeError, ValueError):
                return 0, None
        if src_type == SOURCE_FILE:
            _, resolved, err = validate_video_file_path(str(uri))
            if err:
                return None, err
            if not os.path.isfile(resolved):
                return resolved, "VIDEO_MISSING"
            return resolved, None
        return sanitize_stream_url(str(uri)), None

    def start(self, mode: str = MODE_PREVIEW, async_open: bool = False, initial_delay: float = 0.0) -> tuple[bool, str]:
        # Slot transitions are serialized by CameraManager. Never join a
        # reader/AI worker with the pipeline's telemetry lock held.
        if mode not in (MODE_PREVIEW, MODE_AI):
            return False, "Invalid camera mode."
        if self._thread is not None and self._thread.is_alive():
            return self.set_mode(mode)
        stream_cfg = self.manager.get_defaults()
        with self._lock:
            src_type = self.config.get("source_type", SOURCE_FILE)
            resolved_uri, err = self._resolve_source_uri()
            if err == "VIDEO_MISSING":
                self.mode = MODE_OFF
                self.status = "VIDEO_MISSING"
                self.status_detail = f"Video file not found ({os.path.basename(str(self.config.get('source_uri', '')))})"
                self.last_error = self.status_detail
                return False, self.status_detail
            if err:
                self.mode = MODE_OFF
                self.status = "ERROR"
                self.status_detail = err
                self.last_error = err
                return False, err

            if mode == MODE_AI:
                ok_models, m_err = self._ensure_models()
                if not ok_models:
                    # Keep running safely if dashboard models unavailable (degraded detection banner)
                    self.last_error = m_err or ""

            self.reset_cv_state()
            self._worker_gen += 1
            my_gen = self._worker_gen
            run_stop = threading.Event()
            self._stop_event = run_stop
            self.mode = mode
            self.status = "CONNECTING"
            self.status_detail = f"Opening {self.config.get('name', self.camera_id)}..."
            self.last_error = ""
            self.actual_fps = None
            self.inference_ms = None

            fps_cap = int(self.config.get("fps_cap", 10) or 10)
            if src_type == SOURCE_STREAM:
                if mode == MODE_PREVIEW:
                    out_w = 480
                    eff_fps_cap = 4
                else:
                    out_w = 0 if self.camera_id in getattr(self.manager, "native_cameras", ()) else 960
                    eff_fps_cap = min(15, max(10, fps_cap))
                target_stream_fps = eff_fps_cap
            else:
                out_w = 0
                eff_fps_cap = min(fps_cap, 15) if fps_cap > 0 else 12
                target_stream_fps = 0

            vs = make_video_source(
                source_type=src_type,
                source_uri=resolved_uri,
                camera_name=self.config.get("name", self.camera_id),
                fps_cap=eff_fps_cap,
                reconnect_interval=float(stream_cfg.get("default_reconnect_interval", 5)),
                max_reconnects=int(stream_cfg.get("default_max_reconnects", 20)),
                loop=True,
                stop_event=run_stop,
                output_width=out_w,
                target_fps=target_stream_fps,
                file_threads=1,
            )

            if async_open:
                self._video_source = vs
                t = threading.Thread(
                    target=self._worker_loop,
                    args=(True, my_gen, run_stop, vs, float(initial_delay or 0.0)),
                    name=f"camera-worker-{self.camera_id}",
                    daemon=True,
                )
                self._thread = t
                t.start()
                return True, ""

            opened = vs.open()
            if not opened and getattr(vs, "status", "") != "RECONNECTING":
                vs_status = getattr(vs, "status", "ERROR")
                detail = getattr(vs, "status_detail", "") or "Source could not be opened."
                vs.release()
                self.mode = MODE_OFF
                self.status = "BLOCKED" if vs_status == "BLOCKED" else "ERROR"
                self.status_detail = detail
                self.last_error = detail
                return False, detail

            self._video_source = vs
            info = vs.get_info() or {}
            self.width = int(info.get("width") or 0) or None
            self.height = int(info.get("height") or 0) or None
            self.status = "CONNECTING" if src_type == SOURCE_STREAM else "LIVE"
            self.status_detail = info.get("status_detail", "")

            t = threading.Thread(
                target=self._worker_loop,
                args=(False, my_gen, run_stop, vs),
                name=f"camera-worker-{self.camera_id}",
                daemon=True,
            )
            self._thread = t
            t.start()
            return True, ""

    def _ensure_models(self) -> tuple[bool, str]:
        if self.cv_ctx.get("garbage_model") is not None and self.cv_ctx.get("coco_model") is not None:
            return True, ""
        g_mod, c_mod, err = self.manager.create_model_pair()
        self.cv_ctx["garbage_model"] = g_mod
        self.cv_ctx["coco_model"] = c_mod
        return (g_mod is not None and c_mod is not None), (err or "")

    def _start_ai_worker(self) -> None:
        with self._ai_lock:
            if self.mode != MODE_AI or self._stop_event.is_set():
                return
            if self._ai_thread is not None and self._ai_thread.is_alive():
                return
            # A multisecond inference may still be unwinding after a join
            # timeout. Never let that thread consume a successor's queue.
            self._ai_stop_event = threading.Event()
            self._ai_frame_event.clear()
            self._ai_pending_frame = None
            self._ai_pending_ts = None
            t = threading.Thread(
                target=self._ai_worker_loop,
                args=(self._ai_stop_event,),
                name=f"ai-worker-{self.camera_id}",
                daemon=True,
            )
            self._ai_thread = t
            t.start()

    def _stop_ai_worker(self) -> None:
        ai_t = None
        with self._ai_lock:
            self._ai_stop_event.set()
            self._ai_frame_event.set()
            ai_t = self._ai_thread
        if ai_t is not None and ai_t is not threading.current_thread():
            ai_t.join(timeout=3.0)
        with self._ai_lock:
            if ai_t is not self._ai_thread:
                return
            if ai_t is not None and ai_t.is_alive():
                # A cold CUDA call can outlast the join. Invalidate the old
                # decision and keep its late writes out of the next session.
                self.cv_ctx["disposal_epoch"] = self.cv_ctx.get("disposal_epoch", 0) + 1
                self.cv_ctx = self._new_context()
            self._ai_thread = None
            self._file_start_ack = None
            self._ai_pending_frame = None
            self._ai_pending_ts = None

    def set_mode(self, mode: str) -> tuple[bool, str]:
        if mode == MODE_OFF:
            self.stop()
            return True, ""
        if self._thread is None or not self._thread.is_alive():
            return self.start(mode=mode)
        kind = self.config.get("source_type", SOURCE_FILE)
        if mode == self.mode:
            return True, ""
        if kind == SOURCE_STREAM or (kind == SOURCE_FILE and mode == MODE_AI):
            # A preview can be anywhere in a file. Start the new analysis
            # session from frame zero. Streams reopen at their mode resolution.
            self.stop(status_after="CONNECTING", detail=f"Switching to {mode}...")
            return self.start(mode=mode, async_open=kind == SOURCE_STREAM)
        if mode == MODE_PREVIEW and self.mode == MODE_AI:
            with self._lock:
                self.mode = MODE_PREVIEW
            self._stop_ai_worker()
        with self._lock:
            if mode == MODE_AI and self.mode != MODE_AI:
                self._ensure_models()
                self.reset_cv_state()
                self.mode = mode
                self._start_ai_worker()
            elif mode == MODE_PREVIEW:
                # Release AI models lazily when dropping back to preview to reclaim RAM
                self.cv_ctx["garbage_model"] = None
                self.cv_ctx.pop("general_waste", None)
                self.cv_ctx["coco_model"] = None
                self.inference_ms = None
                self.active_tracks_count = 0
                self.reset_cv_state()
                self.mode = mode
            else:
                self.mode = mode
            return True, ""

    def stop(self, status_after: str = "OFFLINE", detail: str = "") -> None:
        thread = None
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self.mode = MODE_OFF

        self._stop_ai_worker()

        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)

        with self._lock:
            self._thread = None
            if self._video_source is not None:
                try:
                    self._video_source.release()
                except Exception:
                    pass
                self._video_source = None
            self._latest_raw_frame = None
            self.playback = None
            self._latest_jpeg = None
            self._latest_thumb_jpeg = None
            self.cv_ctx["garbage_model"] = None
            self.cv_ctx.pop("general_waste", None)
            self.cv_ctx["coco_model"] = None
            self.reset_cv_state()
            self.status = status_after
            self.status_detail = detail
            self.actual_fps = None
            self.inference_ms = None
            self.active_tracks_count = 0

    def record_verified_event(self, event: dict) -> None:
        with self._lock:
            self.last_event = event
            self.last_violation_ts = time.time()

    def _ai_worker_loop(self, stop=None) -> None:
        """Only this worker owns its generation's tracking and incident state."""
        stop = stop or self._ai_stop_event
        ctx = self.cv_ctx
        while not stop.is_set() and not self._stop_event.is_set():
            if not self._ai_frame_event.wait(timeout=0.5):
                continue
            self._ai_frame_event.clear()
            if stop.is_set() or self._stop_event.is_set():
                break

            with self._ai_lock:
                if stop.is_set():
                    break
                epoch = ctx.get("disposal_epoch", 0)
                frame = self._ai_pending_frame
                if getattr(self, "_ai_pending_epoch", 0) != ctx.get("disposal_epoch", 0):
                    frame = None
                v_ts = self._ai_pending_ts
                ctx["disposal_capture"] = getattr(self, "_disposal_capture", None)
                ctx["disposal_pts"] = getattr(self, "_disposal_pts", None)
                ctx["disposal_source"] = self.config.get("source_type")
                ctx["disposal_frame_index"] = getattr(self, "_disposal_frame_index", None)
                if ctx["disposal_source"] == SOURCE_FILE:
                    ctx["disposal_file"] = self.config.get("source_uri")
                    clip = self.playback
                    ctx["recording_end"] = (clip.count-1)/clip.fps if clip else None
                else:
                    ctx.pop("disposal_file", None)
                self._ai_pending_frame = None
                start_ack = self._file_start_ack
                self._file_start_ack = None

            if frame is None:
                if start_ack is not None:
                    start_ack.set()
                continue

            h, w = frame.shape[:2]
            ctx["video_ts_sec"] = v_ts
            t0 = time.perf_counter()
            failure = None
            try:
                ctx["zones"] = self.manager.get_camera_zones(self.camera_id, w, h)
                self.manager.process_frame(frame, ctx=ctx)
                if (ctx.get("zones") or {}).get("error"):
                    failure = "zones"
                elif any(ctx.get(k) is None for k in ("coco_model", "garbage_model")):
                    failure = "models"
            except Exception as exc:
                failure = "inference"
                print(f"[WARN] camera '{self.camera_id}' process_frame failed: {exc}")
            finally:
                if start_ack is not None:
                    start_ack.set()
            inf_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            ctx["last_inference_ms"] = inf_ms
            tracks_n = (
                len(ctx["garbage_tracks"])
                + len(ctx["trespass_tracks"])
                + len(ctx["nopark_tracks"])
            )
            with self._lock:
                if (self.mode == MODE_AI and stop is self._ai_stop_event and
                        not stop.is_set() and epoch == ctx.get("disposal_epoch", 0)):
                    self._ai_failure = failure
                    if failure is None:
                        self._ai_completed = time.monotonic()
                        self._ai_ticks.append(self._ai_completed)
                        self._ai_calls += 1
                    self.inference_ms = inf_ms
                    self.active_tracks_count = tracks_n
        if getattr(self.manager, "incidents", None):
            self.manager.incidents.finish(ctx)

    def _worker_loop(self, need_open: bool = False, gen: int = 0, stop_evt: threading.Event = None, vs=None, initial_delay: float = 0.0) -> None:
        stop_evt = stop_evt or self._stop_event
        if vs is None:
            vs = self._video_source
        fps_ticks = deque(maxlen=15)
        preview_target_gap = 0.25  # ~4 FPS lightweight preview cadence
        last_preview_ts = 0.0
        stream_t0 = time.monotonic()
        file_frame_idx = 0

        def _is_stale() -> bool:
            return stop_evt.is_set() or (gen != 0 and gen != self._worker_gen)

        def wait_for_file_frame(ack):
            # Never hold the pipeline locks or wait on a stopped consumer.
            while not ack.wait(.05):
                if (_is_stale() or self.mode != MODE_AI or self._ai_stop_event.is_set()
                        or self._ai_thread is None or not self._ai_thread.is_alive()):
                    break

        if initial_delay > 0.0 and stop_evt.wait(initial_delay):
            return

        if need_open:
            if vs is None or _is_stale():
                return
            opened = vs.open()
            if _is_stale() or (not opened and getattr(vs, "status", "") != "RECONNECTING"):
                vs_status = getattr(vs, "status", "ERROR")
                vs_detail = getattr(vs, "status_detail", "") or "Source could not be opened."
                try:
                    vs.release()
                except Exception:
                    pass
                with self._lock:
                    if not _is_stale():
                        self._video_source = None
                        self.mode = MODE_OFF
                        self.status = "BLOCKED" if vs_status == "BLOCKED" else "ERROR"
                        self.status_detail = vs_detail
                        self.last_error = vs_detail
                return
            info = vs.get_info() or {}
            with self._lock:
                if _is_stale():
                    try:
                        vs.release()
                    except Exception:
                        pass
                    return
                self.width = int(info.get("width") or 0) or None
                self.height = int(info.get("height") or 0) or None
                self.status_detail = info.get("status_detail", "") or "Waiting for first video frame..."

        if self.config.get("is_demo_footage") and self.config.get("source_type") == SOURCE_FILE:
            with self._lock:
                if not _is_stale():
                    self.playback = DemoPlayback.open(self.config, get_videos_dir(), vs.get_info())
        if not _is_stale() and self.mode == MODE_AI:
            self._start_ai_worker()

        try:
            while not _is_stale():
                if vs is None:
                    break

                ok, frame = vs.read()
                if _is_stale():
                    break

                if not ok or frame is None:
                    vs_status = getattr(vs, "status", "ERROR")
                    vs_detail = getattr(vs, "status_detail", "")
                    with self._lock:
                        if _is_stale():
                            break
                        self.reconnect_count = getattr(vs, "_reconnect_count", 0)
                        if vs_status == "RECONNECTING":
                            self._latest_jpeg = self._latest_thumb_jpeg = self._latest_raw_frame = None
                            self.actual_fps = None
                            fps_ticks.clear()
                            self.status = "RECONNECTING"
                            self.status_detail = vs_detail
                            continue
                        self.status = "BLOCKED" if vs_status == "BLOCKED" else "ERROR"
                        self.status_detail = vs_detail or "Video stream ended or failed."
                        self.last_error = self.status_detail
                        self.mode = MODE_OFF
                        self.actual_fps = None
                        self.inference_ms = None
                    try:
                        vs.release()
                    except Exception:
                        pass
                    with self._lock:
                        if gen == 0 or gen == self._worker_gen:
                            self._video_source = None
                    break

                now = time.time()
                src_type = self.config.get("source_type", SOURCE_FILE)

                # Throttle cleanly: ~4 FPS & <=480px wide for preview tiles
                with self._lock:
                    if _is_stale():
                        break
                    cur_mode = self.mode
                    fps_cap = int(self.config.get("fps_cap", 10) or 10)

                if cur_mode == MODE_PREVIEW and (now - last_preview_ts) < preview_target_gap:
                    if src_type == SOURCE_FILE:
                        stop_evt.wait(max(0.01, preview_target_gap - (now - last_preview_ts)))
                    continue

                if cur_mode == MODE_AI and src_type == SOURCE_FILE and fps_cap > 0:
                    ai_gap = 1.0 / float(max(1, min(fps_cap, 24)))
                    if fps_ticks and (now - fps_ticks[-1]) < ai_gap:
                        stop_evt.wait(max(0.005, ai_gap - (now - fps_ticks[-1])))

                connection = getattr(vs, "connection_generation", 0)
                if connection != getattr(self, "_connection_generation", connection):
                    self.reset_cv_state()
                self._connection_generation = connection
                if getattr(vs, "did_loop", False):
                    self.reset_cv_state(file_loop=True)
                    file_frame_idx = 0

                # Decoder frames are read-only here. Only the overlay is painted.
                raw_copy = frame
                h, w = raw_copy.shape[:2]
                display_frame = raw_copy
                start_ack = None
                demo = self.playback
                previous = self.cv_ctx.get("latest_overlays")

                if cur_mode == MODE_AI and not _is_stale() and self.mode == MODE_AI:
                    if self._ai_thread is None or not self._ai_thread.is_alive():
                        self._start_ai_worker()
                    if src_type == SOURCE_FILE:
                        vinfo = vs.get_info() or {}
                        src_fps = float(vinfo.get("fps") or 24.0)
                        pts = getattr(vs, "media_seconds", None)
                        v_ts = pts if pts and np.isfinite(pts) else file_frame_idx / max(1., src_fps)
                        file_frame_idx += 1
                    else:
                        v_ts = (getattr(vs, "capture_time", None) or time.monotonic()) - stream_t0

                    with self._ai_lock:
                        # A local file is observed on its media clock. A slow
                        # first inference does not make its first frame stale.
                        self._disposal_capture = (None if src_type == SOURCE_FILE
                                                  else getattr(vs, "capture_time", None))
                        pts = getattr(vs, "media_seconds", None)
                        self._disposal_frame_index = (round(pts*src_fps) if pts is not None and pts > 0
                                                      else file_frame_idx-1) if src_type == SOURCE_FILE else None
                        self._disposal_pts = ((pts if pts is not None and pts > 0 else v_ts)
                                              if src_type == SOURCE_FILE else self._disposal_capture)
                        if self._ai_pending_frame is not None:
                            self.cv_ctx["disposal_drops"] = self.cv_ctx.get("disposal_drops", 0) + 1
                        self._ai_pending_epoch = self.cv_ctx.get("disposal_epoch", 0)
                        if src_type == SOURCE_FILE:
                            start_ack = threading.Event()
                        self._file_start_ack = start_ack
                        self._ai_pending_frame = frame
                        self._ai_pending_ts = v_ts
                        self._ai_frame_event.set()

                    if not demo:
                        display_frame = self.manager.render_cached_overlays(raw_copy.copy(), self.cv_ctx)
                else:
                    last_preview_ts = now
                    if not demo:
                        display_frame = self.manager.render_cached_overlays(
                            raw_copy.copy(), {"camera_id": self.camera_id})

                # Encode JPEGs once in worker:
                # - AI_ACTIVE encodes full-res MJPEG + <=640px wall snapshot
                # - PREVIEW encodes lightweight <=480px Q72 JPEG only (reduces CPU/RAM across 6 streams)
                if demo:
                    # Native media clients need neither a JPEG nor a second
                    # copy of every decoded frame. Encode fallback views on demand.
                    ok_full = ok_thumb = False
                elif cur_mode == MODE_AI:
                    ok_full, buf_full = cv2.imencode(".jpg", display_frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                    thumb_src = display_frame
                    if w > 640:
                        th = max(1, int(round(h * (640.0 / float(w)))))
                        thumb_src = cv2.resize(display_frame, (640, th), interpolation=cv2.INTER_AREA)
                    ok_thumb, buf_thumb = cv2.imencode(".jpg", thumb_src, [cv2.IMWRITE_JPEG_QUALITY, 75])
                else:
                    ok_full, buf_full = False, None
                    thumb_src = display_frame
                    if w > 480:
                        th = max(1, int(round(h * (480.0 / float(w)))))
                        thumb_src = cv2.resize(display_frame, (480, th), interpolation=cv2.INTER_AREA)
                    ok_thumb, buf_thumb = cv2.imencode(".jpg", thumb_src, [cv2.IMWRITE_JPEG_QUALITY, 72])

                t_done = time.time()
                fps_ticks.append(t_done)
                measured_fps = None
                if len(fps_ticks) >= 2:
                    span = fps_ticks[-1] - fps_ticks[0]
                    if span > 0.05:
                        measured_fps = round((len(fps_ticks) - 1) / span, 1)

                if demo and start_ack is not None:
                    # Bind snapshots and overlay metadata to this exact image.
                    wait_for_file_frame(start_ack)
                with self._lock:
                    if _is_stale():
                        break
                    self.status = "LIVE"
                    self.status_detail = getattr(vs, "status_detail", "")
                    self.width = w
                    self.height = h
                    self.actual_fps = measured_fps
                    if cur_mode != MODE_AI:
                        self.inference_ms = None
                        self.active_tracks_count = 0
                    self.reconnect_count = 0
                    self.frame_timestamp = datetime.now().strftime("%H:%M:%S")
                    self.frame_seq += 1
                    self._latest_raw_frame = raw_copy
                    if demo:
                        self._latest_jpeg = self._latest_thumb_jpeg = None
                        current = self.cv_ctx.get("latest_overlays")
                        matched = (cur_mode == self.mode == MODE_AI and start_ack is not None
                                   and start_ack.is_set() and current is not previous)
                        self._snapshot_overlay = current if matched else None
                        if matched:
                            try:
                                demo.record(self._disposal_frame_index, self._disposal_pts, current)
                            except (TypeError, ValueError, KeyError, OverflowError):
                                # A malformed display payload must never stop analysis.
                                demo.overflow = True
                    if ok_full and buf_full is not None:
                        self._latest_jpeg = buf_full.tobytes()
                    elif cur_mode != MODE_AI:
                        self._latest_jpeg = None
                    if ok_thumb and buf_thumb is not None:
                        self._latest_thumb_jpeg = buf_thumb.tobytes()
                # A file can wait for its own AI consumer without losing media
                # time. Live cameras keep the latest-only queue for freshness.
                if not demo and start_ack is not None:
                    wait_for_file_frame(start_ack)
        finally:
            if gen == 0 or gen == self._worker_gen:
                self._stop_ai_worker()

    def get_snapshot_jpeg(self, thumbnail: bool = True):
        with self._lock:
            seq = self.frame_seq
            raw = self._latest_raw_frame if self.playback else None
            overlay = self._snapshot_overlay
            if raw is not None:
                cached = self._latest_thumb_jpeg if thumbnail else self._latest_jpeg
                if cached is not None:
                    return seq, cached
            elif thumbnail and self._latest_thumb_jpeg is not None:
                return seq, self._latest_thumb_jpeg
            elif self._latest_jpeg is not None or self._latest_thumb_jpeg is not None:
                return seq, self._latest_jpeg or self._latest_thumb_jpeg
            else:
                return seq, None

        frame = self.manager.render_cached_overlays(
            raw.copy(), {"camera_id": self.camera_id, "latest_overlays": overlay})
        if thumbnail and frame.shape[1] > 640:
            frame = cv2.resize(frame, (640, round(frame.shape[0]*640/frame.shape[1])), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75 if thumbnail else 82])
        data = encoded.tobytes() if ok else None
        with self._lock:
            if seq == self.frame_seq and raw is self._latest_raw_frame:
                if thumbnail:
                    self._latest_thumb_jpeg = data
                else:
                    self._latest_jpeg = data
        return seq, data

    def get_raw_frame(self):
        with self._lock:
            if self._latest_raw_frame is not None:
                return self._latest_raw_frame.copy()
            return None

    def ai_health(self, status, age):
        # is_ai remains the admission/slot flag, even while awaiting first output.
        if self.mode != MODE_AI:
            return "preview" if self.mode == MODE_PREVIEW else "off"
        if self._ai_failure or status not in ("LIVE", "CONNECTING"):
            return "unavailable"
        if status == "LIVE" and (self._ai_thread is None or not self._ai_thread.is_alive()):
            return "unavailable"
        if status == "CONNECTING" or age is None:
            return "queued"
        if age > 2:
            return "unavailable"
        return "active"

    def ai_fps(self):
        """Completed inference calls, independent of preview render cadence."""
        with self._lock:
            now = time.monotonic()
            ticks = [t for t in self._ai_ticks if now-t <= 5]
        if len(ticks) < 2 or now-ticks[-1] > 2:
            return 0.
        return (len(ticks)-1)/max(.001, now-ticks[0])

    def to_status_dict(self, is_monitored: bool = False, include_uri: bool = True) -> dict:
        with self._lock:
            src_type = self.config.get("source_type", SOURCE_FILE)
            src_uri = self.config.get("source_uri", "")
            file_exists = True
            display_status = self.status
            ai_age = time.monotonic()-self._ai_completed if self._ai_completed is not None else None
            detail = self.status_detail
            stream_health = {}
            if src_type == SOURCE_STREAM and self._video_source is not None:
                source = self._video_source
                if getattr(source, "status", "") in ("RECONNECTING", "BLOCKED", "ERROR"):
                    display_status, detail = source.status, source.status_detail
                received = getattr(source, "_last_received", None)
                stream_health = dict(age_seconds=round(time.monotonic()-received, 2) if received else None,
                                     dropped=getattr(source, "dropped", 0), freezes=getattr(source, "freezes", 0),
                                     retries=getattr(source, "retries", 0))
            if src_type == SOURCE_FILE:
                _, resolved, err = validate_video_file_path(str(src_uri))
                if err or not resolved or not os.path.isfile(resolved):
                    file_exists = False
                    if self.status in ("OFFLINE", "VIDEO_MISSING"):
                        display_status = "VIDEO_MISSING"
                        detail = f"Video file not found ({os.path.basename(str(src_uri))})"

            safe_uri = ""
            if include_uri:
                safe_uri = sanitize_stream_url(src_uri) if src_type == SOURCE_STREAM else str(src_uri)

            zones = self.manager.get_camera_zones(self.camera_id, self.width, self.height) or {}

            return {
                "id": self.camera_id,
                "name": self.config.get("name", self.camera_id),
                "location": self.config.get("location", ""),
                "country": self.config.get("country", ""),
                "agency": self.config.get("agency", ""),
                "attribution": self.config.get("attribution", ""),
                "public_notice": self.config.get("public_notice", "Public CCTV, availability not guaranteed"),
                "is_demo_footage": bool(self.config.get("is_demo_footage", False)),
                "playback": self.playback.status(zones.get("revision")) if self.playback else None,
                "source_type": src_type,
                "source_uri": safe_uri,
                "fps_cap": int(self.config.get("fps_cap", 10) or 10),
                "enabled": bool(self.config.get("enabled", True)),
                "notes": self.config.get("notes", ""),
                "mode": self.mode,
                "is_ai": self.mode == MODE_AI,
                "ai_state": self.ai_health(display_status, ai_age),
                "ai_last_success_age": round(ai_age, 2) if ai_age is not None else None,
                "ai_failure": self._ai_failure,
                "ai_completed": self._ai_calls,
                "ai_fps": round(self.ai_fps(), 2) if self.mode == MODE_AI else None,
                "ai_replaced": self.cv_ctx.get("disposal_drops", 0),
                "is_preview": self.mode == MODE_PREVIEW,
                "is_monitored": bool(is_monitored),
                "running": self.mode in (MODE_PREVIEW, MODE_AI) and self._thread is not None and self._thread.is_alive(),
                "status": display_status,
                "stream_health": stream_health,
                "status_detail": detail,
                "file_exists": file_exists,
                "zones_configured": bool(zones.get("configured")),
                "zone_count": zones.get("count", 0),
                "zone_revision": zones.get("revision", 0),
                "zone_error": zones.get("error"),
                "width": self.width,
                "height": self.height,
                "actual_fps": self.actual_fps,
                "inference_ms": self.inference_ms,
                "frame_timestamp": self.frame_timestamp,
                "frame_seq": self.frame_seq,
                "reconnect_count": self.reconnect_count,
                "active_tracks": self.active_tracks_count,
                "last_error": self.last_error,
                "last_event": self.last_event,
                "last_violation_ts": self.last_violation_ts,
            }


class CameraManager:
    """Thread-safe coordinator for all registered cameras, AI slot budget & telemetry."""

    def __init__(
        self,
        config_path_getter,
        process_frame_fn,
        zones_getter_fn,
        model_factory_fn,
        zones_configured_fn=None,
        render_overlays_fn=None,
    ):
        self._config_path_getter = config_path_getter
        self.process_frame = process_frame_fn
        self.get_camera_zones = zones_getter_fn
        self.create_model_pair = model_factory_fn
        self._zones_configured_fn = zones_configured_fn
        self.render_cached_overlays = render_overlays_fn or (lambda f, ctx=None, **kw: f)

        self._lock = threading.RLock()
        self._pipelines = {}          # cam_id -> CameraPipeline
        self._ordered_ids = []
        self._config_cache = {}
        self._monitored_camera_id = ""
        self._server_start_ts = time.time()
        self._telemetry_history = deque(maxlen=24)
        self._last_telemetry_ts = 0.0
        self._cached_cpu_pct = None
        self._cached_rss_mb = None
        self._wall_viewers = {}       # viewer_key -> last_seen_ts
        self._admin_stopped_ids = set()
        self._reaper_stop = threading.Event()
        self._reaper_thread = None

        if psutil is not None:
            try:
                psutil.cpu_percent(interval=None)
            except Exception:
                pass

        self.reload_registry()

    def has_camera_zones(self, camera_id: str) -> bool:
        if self._zones_configured_fn is not None:
            return bool(self._zones_configured_fn(camera_id))
        return False

    def get_defaults(self) -> dict:
        with self._lock:
            return {
                "default_fps_cap": int(self._config_cache.get("default_fps_cap", 10)),
                "default_reconnect_interval": float(self._config_cache.get("default_reconnect_interval", 5)),
                "default_max_reconnects": int(self._config_cache.get("default_max_reconnects", 20)),
            }

    def get_max_analyzed_cameras(self) -> int:
        env_val = os.environ.get("CIVICGUARD_MAX_ANALYZED_CAMERAS", "").strip()
        if env_val:
            try:
                return max(1, min(8, int(env_val)))
            except ValueError:
                pass
        with self._lock:
            cfg_val = self._config_cache.get("max_analyzed_cameras", 2)
        try:
            return max(1, min(8, int(cfg_val)))
        except (TypeError, ValueError):
            return 2

    def _load_raw_config(self) -> dict:
        cfg_path = self._config_path_getter()
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return data
            except Exception as exc:
                print(f"[WARN] Could not load {cfg_path}: {exc}")
        return {
            "max_analyzed_cameras": 2,
            "cameras": default_six_cameras(),
            "demo_streams": [],
            "default_fps_cap": 10,
            "default_reconnect_interval": 5,
            "default_max_reconnects": 20,
        }

    def reload_registry(self) -> None:
        raw = self._load_raw_config()
        cams_in = raw.get("cameras")
        if not isinstance(cams_in, list) or len(cams_in) == 0:
            cams_in = default_six_cameras()
            raw["cameras"] = cams_in

        with self._lock:
            self._config_cache = raw
            seen_ids = []
            for raw_cam in cams_in:
                if not isinstance(raw_cam, dict) or not raw_cam.get("id"):
                    continue
                cid = str(raw_cam["id"]).strip().lower()
                sanitized_cam = dict(raw_cam)
                sanitized_cam["id"] = cid
                if sanitized_cam.get("source_type") == SOURCE_STREAM:
                    sanitized_cam["source_uri"] = sanitize_stream_url(sanitized_cam.get("source_uri", ""))
                seen_ids.append(cid)
                if cid in self._pipelines:
                    self._pipelines[cid].update_config(sanitized_cam)
                else:
                    self._pipelines[cid] = CameraPipeline(sanitized_cam, self)

            for old_cid in list(self._pipelines.keys()):
                if old_cid not in seen_ids:
                    self._pipelines[old_cid].stop()
                    del self._pipelines[old_cid]

            self._ordered_ids = seen_ids
            if self._monitored_camera_id not in self._pipelines:
                self._monitored_camera_id = self._ordered_ids[0] if self._ordered_ids else ""

    def _persist_registry(self) -> None:
        cfg_path = self._config_path_getter()
        with self._lock:
            data = dict(self._config_cache)
            data["max_analyzed_cameras"] = self.get_max_analyzed_cameras()
            data["cameras"] = [dict(self._pipelines[cid].config) for cid in self._ordered_ids if cid in self._pipelines]
        atomic_json_write(cfg_path, data, indent=2)

    def list_cameras(self, include_uri: bool = True) -> list:
        with self._lock:
            return [
                self._pipelines[cid].to_status_dict(
                    is_monitored=(cid == self._monitored_camera_id),
                    include_uri=include_uri,
                )
                for cid in self._ordered_ids
                if cid in self._pipelines
            ]

    def _ensure_reaper_running(self) -> None:
        if self._reaper_thread is not None and self._reaper_thread.is_alive():
            return
        self._reaper_stop.clear()
        t = threading.Thread(target=self._idle_reaper_loop, name="wall-idle-reaper", daemon=True)
        self._reaper_thread = t
        t.start()

    def _idle_reaper_loop(self) -> None:
        while not self._reaper_stop.wait(5.0):
            try:
                self.reap_idle_viewers(idle_seconds=18.0)
            except Exception:
                pass

    def reap_idle_viewers(self, idle_seconds: float = 18.0) -> None:
        now = time.time()
        to_pause = []
        with self._lock:
            stale = [k for k, ts in self._wall_viewers.items() if (now - ts) > idle_seconds]
            for k in stale:
                del self._wall_viewers[k]
            if not self._wall_viewers:
                to_pause = [
                    p for p in self._pipelines.values()
                    if p.mode == MODE_PREVIEW
                ]
        for p in to_pause:
            with self._lock:
                if not self._wall_viewers and p.mode == MODE_PREVIEW:
                    p.stop()

    def on_wall_visible(self, viewer_key: str, slot_camera_ids: list = None, clear_admin_stop: bool = False) -> None:
        """Records active wall viewer heartbeat and auto-starts stopped wall preview readers."""
        if not viewer_key:
            return
        target_ids = []
        with self._lock:
            self._wall_viewers[str(viewer_key)] = time.time()
            self._ensure_reaper_running()
            wanted = [cid for cid in (slot_camera_ids or self._ordered_ids[:6]) if cid]
            for cid in wanted:
                pipe = self._pipelines.get(cid)
                if pipe is None or not pipe.config.get("enabled", True):
                    continue
                if clear_admin_stop:
                    self._admin_stopped_ids.discard(cid)
                if cid in self._admin_stopped_ids:
                    continue
                if pipe.mode == MODE_OFF and pipe.status in ("OFFLINE",):
                    if pipe.config.get("source_type") == SOURCE_WEBCAM and self._check_webcam_conflict(pipe):
                        continue
                    target_ids.append(pipe)
        for idx, pipe in enumerate(target_ids):
            delay = (0.45 * idx) if pipe.config.get("source_type") == SOURCE_STREAM else 0.0
            with self._lock:
                if (pipe.mode == MODE_OFF and pipe.camera_id not in self._admin_stopped_ids
                        and str(viewer_key) in self._wall_viewers):
                    pipe.start(mode=MODE_PREVIEW, async_open=True, initial_delay=delay)

    def on_wall_hidden(self, viewer_key: str) -> None:
        to_pause = []
        with self._lock:
            self._wall_viewers.pop(str(viewer_key), None)
            if not self._wall_viewers:
                to_pause = [p for p in self._pipelines.values() if p.mode == MODE_PREVIEW]
        for p in to_pause:
            with self._lock:
                if not self._wall_viewers and p.mode == MODE_PREVIEW:
                    p.stop()

    def on_viewer_left(self, viewer_key: str) -> None:
        """Called on user logout; stops preview readers cleanly when no viewers remain."""
        to_stop = []
        with self._lock:
            self._wall_viewers.pop(str(viewer_key), None)
            if not self._wall_viewers:
                to_stop = [p for p in self._pipelines.values() if p.mode != MODE_OFF and
                           not (p.mode == MODE_AI and p.camera_id in getattr(self, "continuous_cameras", ()))]
        for p in to_stop:
            with self._lock:
                if not self._wall_viewers and not (
                        p.mode == MODE_AI and p.camera_id in getattr(self, "continuous_cameras", ())):
                    p.stop()

    def get_pipeline(self, camera_id: str):
        with self._lock:
            return self._pipelines.get(str(camera_id or "").strip().lower())

    def get_monitored_camera_id(self) -> str:
        with self._lock:
            # Prefer a currently active AI camera if monitored id stopped
            if self._monitored_camera_id in self._pipelines:
                p = self._pipelines[self._monitored_camera_id]
                if p.mode == MODE_AI:
                    return self._monitored_camera_id
            for cid in self._ordered_ids:
                p = self._pipelines.get(cid)
                if p and p.mode == MODE_AI:
                    self._monitored_camera_id = cid
                    return cid
            return self._monitored_camera_id

    def set_monitored_camera_id(self, camera_id: str) -> None:
        with self._lock:
            cid = str(camera_id or "").strip().lower()
            if cid in self._pipelines:
                self._monitored_camera_id = cid

    def active_ai_camera_ids(self) -> list:
        with self._lock:
            return [
                cid for cid in self._ordered_ids
                if cid in self._pipelines and self._pipelines[cid].mode == MODE_AI
            ]

    def _check_webcam_conflict(self, target_pipeline: CameraPipeline):
        if target_pipeline.config.get("source_type") != SOURCE_WEBCAM:
            return None
        target_idx = str(target_pipeline.config.get("source_uri", "0")).strip()
        for cid, pipe in self._pipelines.items():
            if cid == target_pipeline.camera_id:
                continue
            if pipe.mode in (MODE_PREVIEW, MODE_AI) and pipe.config.get("source_type") == SOURCE_WEBCAM:
                if str(pipe.config.get("source_uri", "0")).strip() == target_idx:
                    return pipe.config.get("name", cid)
        return None

    def start_camera(self, camera_id: str, mode: str = MODE_PREVIEW, swap_camera_id: str = None):
        with self._lock:
            pipe = self.get_pipeline(camera_id)
            if pipe is None:
                return False, f"Unknown camera '{camera_id}'.", 404

            conflict_name = self._check_webcam_conflict(pipe)
            if conflict_name:
                return False, f"Webcam device is already active on '{conflict_name}'. Stop it first.", 409

            swap_pipe = None
            if mode == MODE_AI:
                ai_ids = self.active_ai_camera_ids()
                max_ai = self.get_max_analyzed_cameras()
                if pipe.camera_id not in ai_ids and len(ai_ids) >= max_ai:
                    if swap_camera_id and swap_camera_id in ai_ids:
                        swap_pipe = self._pipelines.get(swap_camera_id)
                        if swap_pipe:
                            paused, reason = swap_pipe.set_mode(MODE_PREVIEW)
                            if not paused:
                                return False, reason or "Could not free an AI slot.", 409
                    else:
                        return (
                            False,
                            f"AI slot budget full ({len(ai_ids)}/{max_ai} active). Pause or switch an analyzed camera first.",
                            409,
                        )

            self._admin_stopped_ids.discard(pipe.camera_id)
            ok, err = pipe.start(mode=mode)
            if not ok:
                # A synchronous open failure must not silently consume the
                # existing camera's analysis slot.
                if swap_pipe is not None:
                    restored, reason = swap_pipe.start(mode=MODE_AI)
                    if not restored:
                        err = f"{err}. Failed to restore AI on {swap_pipe.camera_id}: {reason}"
                code = 404 if pipe.status == "VIDEO_MISSING" else 500
                return False, err or "Failed to start camera.", code
            if mode == MODE_AI:
                self._monitored_camera_id = pipe.camera_id
            return True, "", 200

    def stop_camera(self, camera_id: str):
        with self._lock:
            pipe = self.get_pipeline(camera_id)
            if pipe is None:
                return False, f"Unknown camera '{camera_id}'.", 404
            self._admin_stopped_ids.add(pipe.camera_id)
            pipe.stop()
            return True, "", 200

    def switch_monitored_camera(self, camera_id: str, preserve_other_ai: bool = False):
        """Switches active AI monitoring to `camera_id`.
        In Phase 1 click-to-monitor workflow, demotes existing AI camera(s) to
        PREVIEW (or respects `preserve_other_ai` up to MAX_ANALYZED_CAMERAS) so the
        target camera gets AI MONITORING cleanly and rolls back on failure."""
        with self._lock:
            target = self.get_pipeline(camera_id)
            if target is None:
                return False, f"Unknown camera '{camera_id}'.", 404

            conflict_name = self._check_webcam_conflict(target)
            if conflict_name:
                return False, f"Webcam device is already active on '{conflict_name}'.", 409

            prev_monitored = self._monitored_camera_id
            prev_ai_ids = self.active_ai_camera_ids()
            max_ai = self.get_max_analyzed_cameras()

            demoted = []
            if not preserve_other_ai:
                for cid in prev_ai_ids:
                    if cid != target.camera_id:
                        self._pipelines[cid].set_mode(MODE_PREVIEW)
                        demoted.append(cid)
            elif target.camera_id not in prev_ai_ids and len(prev_ai_ids) >= max_ai:
                # Demote oldest active AI camera not equal to target
                demote_id = prev_ai_ids[0]
                self._pipelines[demote_id].set_mode(MODE_PREVIEW)
                demoted.append(demote_id)

            self._admin_stopped_ids.discard(target.camera_id)
            ok, err = target.start(mode=MODE_AI)
            if not ok:
                # Revert any demotions so operator does not lose active AI coverage
                for cid in demoted:
                    self._pipelines[cid].start(mode=MODE_AI)
                self._monitored_camera_id = prev_monitored
                code = 404 if target.status == "VIDEO_MISSING" else 500
                return False, err or "Failed to switch monitored camera.", code

            self._monitored_camera_id = target.camera_id
            return True, "", 200

    def set_camera_ai(self, camera_id: str, enable_ai: bool, swap_camera_id: str = None):
        with self._lock:
            pipe = self.get_pipeline(camera_id)
            if pipe is None:
                return False, f"Unknown camera '{camera_id}'.", 404

            if enable_ai:
                return self.start_camera(camera_id, mode=MODE_AI, swap_camera_id=swap_camera_id)

            # Turning AI off: revert cleanly to PREVIEW if currently running, else OFF
            if pipe.mode == MODE_AI:
                pipe.set_mode(MODE_PREVIEW)
                if self._monitored_camera_id == pipe.camera_id:
                    remaining = self.active_ai_camera_ids()
                    if remaining:
                        self._monitored_camera_id = remaining[0]
            return True, "", 200

    def create_camera(self, payload: dict):
        cleaned, err = validate_camera_payload(payload, partial=False)
        if err:
            return None, err, 400
        with self._lock:
            cid = cleaned["id"]
            if cid in self._pipelines:
                return None, f"Camera ID '{cid}' already exists.", 409
            self._pipelines[cid] = CameraPipeline(cleaned, self)
            self._ordered_ids.append(cid)
            self._persist_registry()
            return self._pipelines[cid].to_status_dict(is_monitored=(cid == self._monitored_camera_id)), "", 201

    def update_camera(self, camera_id: str, payload: dict):
        cid = str(camera_id or "").strip().lower()
        with self._lock:
            pipe = self._pipelines.get(cid)
            if pipe is None:
                return None, f"Unknown camera '{cid}'.", 404
            merged = dict(pipe.config)
            cleaned, err = validate_camera_payload({**merged, **payload, "id": cid}, partial=False)
            if err:
                return None, err, 400

            was_running = pipe.mode in (MODE_PREVIEW, MODE_AI)
            prev_mode = pipe.mode
            source_changed = (
                cleaned["source_type"] != pipe.config.get("source_type")
                or cleaned["source_uri"] != pipe.config.get("source_uri")
            )
            pipe.update_config(cleaned)
            self._persist_registry()
            if was_running and source_changed:
                pipe.stop()
                pipe.start(mode=prev_mode)
            return pipe.to_status_dict(is_monitored=(cid == self._monitored_camera_id)), "", 200

    def delete_camera(self, camera_id: str):
        cid = str(camera_id or "").strip().lower()
        with self._lock:
            pipe = self._pipelines.get(cid)
            if pipe is None:
                return False, f"Unknown camera '{cid}'.", 404
            if len(self._ordered_ids) <= 1:
                return False, "At least one registered camera must remain.", 400
            pipe.stop()
            del self._pipelines[cid]
            self._ordered_ids = [x for x in self._ordered_ids if x != cid]
            if self._monitored_camera_id == cid:
                self._monitored_camera_id = self._ordered_ids[0] if self._ordered_ids else ""
            self._persist_registry()
            return True, "", 200

    def test_camera_connection(self, payload: dict) -> dict:
        """Admin-only synchronous single-frame connection probe without altering running tiles."""
        src_type = str(payload.get("source_type", SOURCE_FILE)).strip().lower()
        raw_uri = payload.get("source_uri", "")
        if src_type == SOURCE_FILE:
            rel_uri, resolved, err = validate_video_file_path(str(raw_uri or ""))
            if err:
                return {"ok": False, "reachable": False, "error": err}
            if not os.path.isfile(resolved):
                return {"ok": False, "reachable": False, "error": f"Video file not found ({os.path.basename(rel_uri)})"}
            cap = cv2.VideoCapture(resolved)
            ok = cap.isOpened()
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) if ok else 0
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) if ok else 0
            fps = round(float(cap.get(cv2.CAP_PROP_FPS) or 0), 1) if ok else 0
            ret, _ = cap.read() if ok else (False, None)
            cap.release()
            if ok and ret:
                return {"ok": True, "reachable": True, "detail": f"Readable {w}x{h} @ {fps} FPS", "width": w, "height": h, "fps": fps}
            return {"ok": False, "reachable": False, "error": "Video file exists but could not be decoded."}

        if src_type == SOURCE_STREAM:
            safe_url, err = validate_stream_url(str(raw_uri or ""))
            if err:
                return {"ok": False, "reachable": False, "error": err}
            vs = make_video_source(SOURCE_STREAM, safe_url, camera_name="Test Probe", fps_cap=5, reconnect_interval=1, max_reconnects=1)
            opened = vs.open()
            info = vs.get_info() or {}
            detail = vs.status_detail
            vs.release()
            if opened:
                w = info.get("width")
                h = info.get("height")
                return {"ok": True, "reachable": True, "detail": f"Stream connected ({w}x{h})" if w and h else "Stream connected", "width": w, "height": h}
            return {"ok": False, "reachable": False, "error": detail or "Stream unreachable."}

        if src_type == SOURCE_WEBCAM:
            try:
                idx = int(str(raw_uri or "0").strip())
                if idx < 0 or idx > 10:
                    raise ValueError
            except ValueError:
                return {"ok": False, "reachable": False, "error": "Webcam index must be 0-10."}
            cap = cv2.VideoCapture(idx)
            ok = cap.isOpened()
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) if ok else 0
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) if ok else 0
            cap.release()
            if ok:
                return {"ok": True, "reachable": True, "detail": f"Webcam [{idx}] ready ({w}x{h})", "width": w, "height": h}
            return {"ok": False, "reachable": False, "error": f"Webcam [{idx}] unavailable."}

        return {"ok": False, "reachable": False, "error": "Invalid source type."}

    def record_event_on_camera(self, camera_id: str, event: dict) -> None:
        pipe = self.get_pipeline(camera_id)
        if pipe is not None:
            pipe.record_verified_event(event)

    def get_system_telemetry(self) -> dict:
        now = time.time()
        uptime_sec = max(0, int(now - self._server_start_ts))

        ai_ids = self.active_ai_camera_ids()
        ai_fps_vals = []
        for cid in ai_ids:
            p = self._pipelines.get(cid)
            if p:
                ai_fps_vals.append(p.ai_fps())
        agg_ai_fps = round(sum(ai_fps_vals), 1) if ai_fps_vals else None

        with self._lock:
            if (now - self._last_telemetry_ts) >= 1.5 or self._cached_rss_mb is None:
                self._last_telemetry_ts = now
                if psutil is not None:
                    try:
                        val = round(float(psutil.cpu_percent(interval=None)), 1)
                        if self._cached_cpu_pct is None or val > 0.0:
                            self._cached_cpu_pct = val
                        elif (now - self._server_start_ts) > 3.0:
                            self._cached_cpu_pct = val
                        self._cached_rss_mb = round(float(psutil.Process(os.getpid()).memory_info().rss) / (1024 * 1024), 1)
                    except Exception:
                        pass
                self._telemetry_history.append({
                    "cpu": self._cached_cpu_pct,
                    "rss_mb": self._cached_rss_mb,
                    "ai_fps": agg_ai_fps,
                })
            cpu_pct = self._cached_cpu_pct
            rss_mb = self._cached_rss_mb
            history = list(self._telemetry_history)

        return {
            "uptime_seconds": uptime_sec,
            "cpu_percent": cpu_pct,
            "rss_mb": rss_mb,
            "aggregate_ai_fps": agg_ai_fps,
            "history": history,
        }

    def stop_all(self) -> None:
        self._reaper_stop.set()
        with self._lock:
            self._wall_viewers.clear()
            pipes = list(self._pipelines.values())
        for p in pipes:
            p.stop()
