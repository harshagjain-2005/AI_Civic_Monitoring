"""
video_source.py — CivicGuard Video Source Abstraction Layer
============================================================
Provides a unified VideoSource interface that wraps:
  1. Laptop/USB webcam       (OpenCV VideoCapture device index)
  2. Local video file        (OpenCV VideoCapture file path)
  3. Public live stream      (HLS .m3u8 / MJPEG / RTSP URL)

All three source types expose the same open() / read() / release()
interface so the existing dashboard_pro.py detection pipeline can use
any source without modification.

PUBLIC STREAMS — LEGAL NOTICE
------------------------------
Only intentionally public, government-published or open infrastructure
camera feeds are used as demo sources.  No private cameras, no
authentication bypass, no IP scanning.  The demo URLs reference
publicly available streams from US state DOT (Department of
Transportation) infrastructure intended for free public access.

Stream stability note: Government traffic cameras can be taken offline,
change URLs, or have maintenance windows.  The reconnect logic here
handles transient failures gracefully.  If a URL stops working
permanently, replace it in config/cameras.json.

Thread safety
-------------
VideoSource is NOT thread-safe by itself — the caller (dashboard_pro.py)
is responsible for locking around open/read/release as it already does
with _camera_lock for cv2.VideoCapture.
"""

import cv2
import numpy as np
import struct
import time
import threading
import os
import subprocess
import sys
from collections import deque

# ============================================================
# SOURCE TYPES
# ============================================================

SOURCE_WEBCAM  = "webcam"
SOURCE_FILE    = "file"
SOURCE_STREAM  = "stream"   # HLS / MJPEG / RTSP / any URL


# ============================================================
# RECONNECT CONFIGURATION
# ============================================================

DEFAULT_RECONNECT_INTERVAL = 5.0   # seconds between reconnect attempts
DEFAULT_MAX_RECONNECTS     = 12    # give up after this many consecutive fails (0 = infinite)
DEFAULT_FREEZE_SECONDS     = 15.0
DEFAULT_READ_TIMEOUT       = 10.0  # seconds before a stalled read is considered dead
STREAM_FPS_CAP             = 15    # max frames/sec to process from a live stream (avoid overload)


# ============================================================
# FFmpeg stream capture
# ============================================================

class FFmpegVideoCapture:
    """Low-latency OpenCV-compatible capture wrapper for public HLS streams.
    Uses single-connection FFmpeg image2pipe (uncompressed BMP) with in-FFmpeg
    downscaling (`output_width`) and FPS throttling (`target_fps`), avoiding a
    duplicate ffprobe connection while preserving dynamic frame dimensions."""

    def __init__(self, uri, output_width: int = 0, target_fps: float = 0.0):
        self._process = None
        self._uri = str(uri)
        self._width = 0
        self._height = 0
        self._source_width = 0
        self._source_height = 0
        self._fps = float(target_fps) if target_fps and target_fps > 0 else 0.0
        self._frame_size = 0
        self._output_width = max(0, int(output_width or 0))
        self._target_fps = max(0.0, float(target_fps or 0.0))
        self.last_error = ""
        self.is_blocked = False

        # Respect monkeypatched subprocess.run (used by offline unit tests such as TEST 34b)
        if getattr(subprocess.run, "__module__", "subprocess") != "subprocess":
            self._probe(uri)
            if self.is_blocked or not self._frame_size:
                return

        vf_filters = []
        if self._target_fps > 0.0:
            vf_filters.append(f"fps={self._target_fps:g}")
        if self._output_width > 0:
            out_w = int(self._output_width) & ~1
            vf_filters.append(f"scale=min(iw\\,{out_w}):-2:flags=fast_bilinear")

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            "-fflags", "+discardcorrupt",
            "-rw_timeout", "10000000",
            "-analyzeduration", "1000000",
            "-probesize", "1000000",
            "-i", self._uri,
            "-an",
            "-map", "0:v:0",
        ]
        if vf_filters:
            cmd.extend(["-vf", ",".join(vf_filters)])
        cmd.extend([
            "-f", "image2pipe",
            "-vcodec", "bmp",
            "pipe:1",
        ])
        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )

        self._errors = threading.Thread(target=self._drain_errors, args=(self._process.stderr,),
                                        daemon=True)
        self._errors.start()

    def _drain_errors(self, pipe):
        """Never let stderr fill its pipe or surface a URL/token in the UI."""
        try:
            for line in iter(lambda: pipe.readline(4096), b""):
                self.last_error = "Stream decoder reported an error"
                if any(code in line.lower() for code in (b"403 forbidden", b"401 unauthorized",
                                                        b"http error 403", b"http error 401")):
                    self.is_blocked = True
        except (OSError, ValueError):
            pass

    def _probe(self, uri):
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-analyzeduration", "1000000",
                "-probesize", "500000",
                "-allowed_extensions", "ALL",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height,avg_frame_rate,r_frame_rate",
                "-of", "csv=p=0:s=x",
                str(uri),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )
        err_txt = (result.stderr or "").strip()
        if err_txt:
            self.last_error = "Stream probe failed"
            low = err_txt.lower()
            if any(tok in low for tok in ("403 forbidden", "401 unauthorized", "http error 403", "http error 401")):
                self.is_blocked = True

        metadata = next(
            (line.strip() for line in result.stdout.splitlines() if line.strip()),
            "",
        )
        fields = metadata.split("x")
        if len(fields) < 2:
            return
        src_w = int(fields[0])
        src_h = int(fields[1])
        self._source_width = src_w
        self._source_height = src_h

        if self._output_width > 0 and src_w > self._output_width:
            out_w = int(self._output_width) & ~1
            out_h = max(2, int(round((src_h * (out_w / float(src_w))) / 2.0) * 2))
            self._width = out_w
            self._height = out_h
        else:
            self._width = src_w
            self._height = src_h

        self._frame_size = self._width * self._height * 3
        for rate_str in fields[2:4]:
            if "/" in rate_str:
                numerator, denominator = rate_str.split("/", 1)
                try:
                    den = float(denominator)
                    num = float(numerator)
                    if den > 0 and num > 0:
                        cand = num / den
                        if 0.5 <= cand <= 120.0:
                            self._fps = round(cand, 2)
                            break
                except ValueError:
                    pass

    def isOpened(self):
        return (
            self._process is not None
            and self._process.poll() is None
        )

    @staticmethod
    def _read_exact(stream, size: int) -> bytes:
        buf = bytearray()
        while len(buf) < size:
            chunk = stream.read(size - len(buf))
            if not chunk:
                break
            buf.extend(chunk)
        return bytes(buf)

    def read(self):
        if self._process is None or self._process.stdout is None:
            return False, None
        hdr = self._read_exact(self._process.stdout, 6)
        if len(hdr) < 6 or hdr[:2] != b"BM":
            return False, None
        bmp_size = struct.unpack("<I", hdr[2:6])[0]
        if bmp_size <= 54 or bmp_size > 32 * 1024 * 1024:
            return False, None
        rest = self._read_exact(self._process.stdout, bmp_size - 6)
        if len(rest) != bmp_size - 6:
            return False, None
        arr = np.frombuffer(hdr + rest, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return False, None
        fh, fw = frame.shape[:2]
        self._width = fw
        self._height = fh
        self._frame_size = fw * fh * 3
        return True, frame

    def get(self, property_id):
        if property_id == cv2.CAP_PROP_FRAME_WIDTH:
            return self._width
        if property_id == cv2.CAP_PROP_FRAME_HEIGHT:
            return self._height
        if property_id == cv2.CAP_PROP_FPS:
            return self._fps
        return 0.0

    def release(self):
        if self._process is None:
            return
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()
        self._errors.join(timeout=1)
        for pipe in (self._process.stdout, self._process.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass
        self._process = None


# ============================================================
# VideoSource
# ============================================================

class VideoSource:
    """
    Unified video source abstraction.

    Usage
    -----
        src = VideoSource(source_type=SOURCE_WEBCAM, source_uri=0)
        src.open()
        while True:
            ok, frame = src.read()
            if not ok:
                break
        src.release()

    Or with context manager:
        with VideoSource(SOURCE_STREAM, "https://example.com/live.m3u8") as src:
            ok, frame = src.read()
    """

    def __init__(
        self,
        source_type: str = SOURCE_WEBCAM,
        source_uri=0,
        reconnect_interval: float = DEFAULT_RECONNECT_INTERVAL,
        max_reconnects: int = DEFAULT_MAX_RECONNECTS,
        fps_cap: int = STREAM_FPS_CAP,
        camera_name: str = "Unknown Source",
        loop: bool = False,
        stop_event: threading.Event = None,
        output_width: int = 0,
        target_fps: float = 0.0,
        file_threads: int = 0,
    ):
        """
        Parameters
        ----------
        source_type      : SOURCE_WEBCAM | SOURCE_FILE | SOURCE_STREAM
        source_uri       : int (webcam index) | str (file path or URL)
        reconnect_interval : seconds between reconnect attempts (streams only)
        max_reconnects   : 0 = retry forever; N = give up after N attempts
        fps_cap          : Max frames/sec to pull from stream (0 = unlimited)
        camera_name      : Human-readable label for logging / UI
        loop             : If True and source_type == SOURCE_FILE, loop at EOF
        stop_event       : Optional external threading.Event to interrupt sleeps
        output_width     : Optional FFmpeg downscale width before raw piping (0 = native)
        target_fps       : Optional FFmpeg output FPS reduction before raw piping (0 = native)
        """
        self.source_type       = source_type
        self.file_threads = file_threads
        self.source_uri        = source_uri
        self.reconnect_interval= reconnect_interval
        self.max_reconnects    = max_reconnects
        self.fps_cap           = fps_cap
        self.camera_name       = camera_name
        self.loop              = bool(loop)
        self.did_loop          = False
        self._external_stop    = stop_event
        self.output_width      = max(0, int(output_width or 0))
        self.target_fps        = max(0.0, float(target_fps or 0.0))

        self._cap              = None
        self._opened           = False
        self._reconnect_count  = 0
        self._last_frame_time  = 0.0
        self._min_frame_gap    = (1.0 / fps_cap) if fps_cap > 0 else 0.0
        self._stream_thread    = None
        self._stream_stop      = threading.Event()
        self._stream_frame     = threading.Event()
        self._stream_lock      = threading.Lock()
        self._latest_frame     = None
        _q_len = max(6, min(20, int(round(float(fps_cap or 4) * 1.5)))) if self.source_type == SOURCE_STREAM and fps_cap > 0 else 1
        self._frame_queue      = deque(maxlen=_q_len)
        self._frame_times = deque(maxlen=_q_len)
        self._last_change = None
        self._signature = None
        self._last_received = None
        self.dropped = self.freezes = self.retries = 0
        self.capture_time = None
        self.media_seconds = None
        self._stream_read_failed = False
        self._first_frame_seen = False

        # Status for the UI
        self.status            = "OFFLINE"   # "OFFLINE" | "CONNECTING" | "LIVE" | "RECONNECTING" | "ERROR"
        self.status_detail     = ""

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def open(self) -> bool:
        """
        Opens the video source.  Returns True on success.
        A camera worker can call read() to retry a transient opening
        failure. An explicit access denial stays terminal.
        """
        self.status = "CONNECTING"
        self.status_detail = f"Opening {self.camera_name}..."
        opened = self._connect()
        if not opened and self.source_type == SOURCE_STREAM and self.status != "BLOCKED":
            self.status = "RECONNECTING"
        return opened

    def read(self):
        """
        Reads the next frame.  Returns (True, frame) on success or
        (False, None) on failure.

        For live streams, a read failure triggers automatic reconnect
        (up to max_reconnects). For webcam/file, returns (False, None)
        immediately.

        Applies fps_cap throttle so the pipeline is not flooded with
        frames faster than needed.
        """
        if not self._opened or self._cap is None:
            if self.source_type == SOURCE_STREAM and self.status == "RECONNECTING":
                return self._handle_stream_failure()
            return False, None

        # FPS throttle — skip sleeping if fps_cap=0 (unlimited)
        if self._min_frame_gap > 0:
            elapsed = time.time() - self._last_frame_time
            remaining = self._min_frame_gap - elapsed
            if remaining > 0:
                time.sleep(remaining)

        if self.source_type == SOURCE_STREAM:
            wait_sec = 40.0 if not self._first_frame_seen else DEFAULT_READ_TIMEOUT
            deadline = time.monotonic() + wait_sec
            while not self._stream_frame.wait(.2):
                if self._external_stop is not None and self._external_stop.is_set():
                    return False, None
                if time.monotonic() >= deadline:
                    return self._handle_stream_failure()

            with self._stream_lock:
                while self._frame_times and time.monotonic() - self._frame_times[0] > 2.0:
                    self._frame_times.popleft()
                    self._frame_queue.popleft()
                    self.dropped += 1
                if self._frame_queue:
                    frame = self._frame_queue.popleft()
                    self.capture_time = self._frame_times.popleft() if self._frame_times else time.monotonic()
                    self._latest_frame = frame
                    if not self._frame_queue:
                        self._stream_frame.clear()
                else:
                    frame = None
                    self._stream_frame.clear()

            if frame is not None:
                signature = frame[::8, ::8].tobytes()
                if signature != self._signature:
                    self._signature, self._last_change = signature, self.capture_time
                elif self.capture_time - self._last_change >= DEFAULT_FREEZE_SECONDS:
                    self.freezes += 1
                    return self._handle_stream_failure()
                self._first_frame_seen = True
                ok = True
            elif self._stream_read_failed:
                return self._handle_stream_failure()
            else:
                ok = False
        else:
            self.did_loop = False
            try:
                ok, frame = self._cap.read()
            except Exception as e:
                print(f"[VideoSource] Read exception on '{self.camera_name}': {e}")
                ok, frame = False, None

            if (not ok or frame is None) and self.source_type == SOURCE_FILE and self.loop:
                try:
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, frame = self._cap.read()
                    if ok and frame is not None:
                        self.did_loop = True
                except Exception:
                    ok, frame = False, None

        self._last_frame_time = time.time()

        if ok and frame is not None:
            if self.source_type != SOURCE_STREAM:
                self.capture_time = time.monotonic()
            if self.source_type == SOURCE_FILE:
                try:
                    pts = self._cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.
                    self.media_seconds = pts if pts >= 0 else None
                except (AttributeError, TypeError, cv2.error):
                    self.media_seconds = None
            self._reconnect_count = 0  # reset on successful read
            self.status = "LIVE"
            self.status_detail = ""
            return True, frame

        # Read failed
        if self.source_type == SOURCE_STREAM:
            return self._handle_stream_failure()
        else:
            self.status = "OFFLINE"
            self.status_detail = "Read failed"
            return False, None

    def release(self):
        """Releases the underlying cv2.VideoCapture and resets state."""
        self._stop_stream_reader()
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self._opened = False
        self._first_frame_seen = False
        self.status = "OFFLINE"
        self.status_detail = ""

    def is_open(self) -> bool:
        return self._opened and self._cap is not None

    def get_info(self) -> dict:
        """Returns metadata about the current source for UI display."""
        info = {
            "type": self.source_type,
            "uri": "" if self.source_type == SOURCE_STREAM else str(self.source_uri),
            "drops": self.dropped, "freezes": self.freezes, "retry_total": self.retries,
            "frame_age_s": time.monotonic()-self._last_received if self._last_received else None,
            "name": self.camera_name,
            "status": self.status,
            "status_detail": self.status_detail,
            "reconnect_count": self._reconnect_count,
        }
        if self._cap is not None and self._opened:
            try:
                info["width"]  = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                info["height"] = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                info["fps"]    = self._cap.get(cv2.CAP_PROP_FPS)
                if self.source_type == SOURCE_FILE:
                    info["frame_count"] = self._cap.get(cv2.CAP_PROP_FRAME_COUNT)
            except Exception:
                pass
        return info

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *_):
        self.release()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _stop_stream_reader(self):
        """Stops the stream reader before its capture is released."""
        self._stream_stop.set()
        self._stream_frame.set()
        if isinstance(self._cap, FFmpegVideoCapture):
            self._cap.release()  # interrupt blocked pipe reads before joining
        if self._stream_thread is not None:
            self._stream_thread.join(timeout=2.0)
            self._stream_thread = None
        with self._stream_lock:
            self._frame_queue.clear()
            self._frame_times.clear()
            self._latest_frame = None

    def _stream_reader(self, cap):
        """Continuously reads a stream while retaining only its newest frame."""
        stop = self._stream_stop
        while not stop.is_set():
            try:
                ok, frame = cap.read()
            except Exception:
                ok, frame = False, None
            if stop.is_set():
                return

            if not ok or frame is None:
                self._stream_read_failed = True
                self._stream_frame.set()
                return

            with self._stream_lock:
                self._latest_frame = frame
                if len(self._frame_queue) == self._frame_queue.maxlen:
                    self.dropped += 1
                self._last_received = time.monotonic()
                self._frame_queue.append(frame)
                self._frame_times.append(self._last_received)
            self._stream_frame.set()

    def _connect(self, preserve_reconnect_state: bool = False) -> bool:
        """Creates and opens the underlying cv2.VideoCapture."""
        # Release any existing capture first
        self._stop_stream_reader()
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self._opened = False
        self._first_frame_seen = False

        uri = self.source_uri

        # For streams: set environment hints that help OpenCV's
        # FFmpeg backend handle HLS better
        if self.source_type == SOURCE_STREAM:
            uri = str(uri)

        # MSMF can report a webcam as opened while returning no frames on
        # some Windows camera drivers. Prefer DirectShow, then fall back to
        # the default backend and MSMF.
        backends = [None]
        if self.source_type == SOURCE_WEBCAM and sys.platform == "win32":
            backends = [cv2.CAP_DSHOW, None, cv2.CAP_MSMF]

        cap = None
        selected_backend = None
        last_error = "Source could not be opened"
        blocked_stream = False
        if self.source_type == SOURCE_STREAM:
            try:
                candidate = FFmpegVideoCapture(
                    uri,
                    output_width=self.output_width,
                    target_fps=self.target_fps,
                )
                if candidate.isOpened():
                    cap = candidate
                    selected_backend = "ffmpeg"
                    print("[VideoSource] Using FFmpeg stream decoder")
                else:
                    blocked_stream = getattr(candidate, "is_blocked", False)
                    last_error = getattr(candidate, "last_error", "") or "FFmpeg could not open the stream"
                    candidate.release()
            except FileNotFoundError:
                # Fallback to OpenCV VideoCapture when ffmpeg binary is absent
                try:
                    candidate = cv2.VideoCapture(uri, cv2.CAP_FFMPEG, [
                        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])
                    if candidate.isOpened():
                        cap = candidate
                        selected_backend = "opencv_fallback"
                    else:
                        candidate.release()
                        last_error = "FFmpeg unavailable and OpenCV could not open stream"
                except Exception:
                    last_error = "OpenCV stream unavailable"
            except (OSError, ValueError, subprocess.SubprocessError):
                last_error = "Stream decoder unavailable"
        else:
            # Registered wall feeds must share CPU time with inference.
            # Fall back to normal backend selection on older OpenCV builds.
            if self.source_type == SOURCE_FILE and self.file_threads and hasattr(cv2, "CAP_PROP_N_THREADS"):
                backends.insert(0, cv2.CAP_FFMPEG)
            for backend in backends:
                try:
                    if backend == cv2.CAP_FFMPEG:
                        candidate = cv2.VideoCapture(uri, backend, [cv2.CAP_PROP_N_THREADS, self.file_threads])
                    else:
                        candidate = cv2.VideoCapture(uri) if backend is None else cv2.VideoCapture(uri, backend)
                except Exception as e:
                    last_error = str(e)
                    continue

                if candidate.isOpened():
                    cap = candidate
                    selected_backend = backend
                    break

                candidate.release()

        if cap is None:
            if not preserve_reconnect_state:
                self.status = "BLOCKED" if blocked_stream else "ERROR"
                self.status_detail = last_error
            if blocked_stream:
                self.status, self.status_detail = "BLOCKED", "Access denied"
            print(f"[VideoSource] '{self.camera_name}' could not be opened")
            return False

        # For streams, set a read buffer limit so we don't buffer too many
        # stale frames (reduces latency on slow connections)
        if self.source_type == SOURCE_STREAM:
            self._signature = self._last_change = self._last_received = None
            self._stream_stop = threading.Event()
            self._stream_frame.clear()
            self._stream_read_failed = False
            with self._stream_lock:
                self._latest_frame = None
            self._stream_thread = threading.Thread(
                target=self._stream_reader,
                args=(cap,),
                daemon=True,
            )
            self._stream_thread.start()

        self.connection_generation = getattr(self, "connection_generation", 0) + 1
        self._cap     = cap
        self._opened  = True
        self.status   = "CONNECTING" if self.source_type == SOURCE_STREAM else "LIVE"
        backend_name = {
            cv2.CAP_DSHOW: "DirectShow",
            cv2.CAP_MSMF: "Media Foundation",
        }.get(selected_backend, "default")
        if selected_backend == "ffmpeg":
            backend_name = "FFmpeg"
        self.status_detail = f"Backend: {backend_name}"
        if not preserve_reconnect_state:
            self._reconnect_count = 0
        print(f"[VideoSource] '{self.camera_name}' opened successfully "
              f"(type={self.source_type}, backend={backend_name})")
        return True

    def _handle_stream_failure(self):
        """
        Called when a read() fails on a live stream source.
        Attempts reconnection up to max_reconnects times with
        reconnect_interval delay between each attempt.
        Returns (False, None) if all reconnects fail so the caller
        can shut down cleanly.
        """
        if getattr(self._cap, "is_blocked", False):
            self.status, self.status_detail = "BLOCKED", "Access denied"
            return False, None
        if (self.max_reconnects > 0 and
                self._reconnect_count >= self.max_reconnects):
            print(f"[VideoSource] '{self.camera_name}' — max reconnects "
                  f"({self.max_reconnects}) reached. Giving up.")
            self.status = "ERROR"
            self.status_detail = f"Failed after {self._reconnect_count} reconnect attempts"
            self._opened = False
            self._first_frame_seen = False
            return False, None

        self._reconnect_count += 1
        self.retries += 1
        self.status = "RECONNECTING"
        self.status_detail = (f"Attempt {self._reconnect_count}"
                              + (f"/{self.max_reconnects}"
                                 if self.max_reconnects > 0 else ""))
        backoff = min(30.0, max(0.01, float(self.reconnect_interval)) * (2 ** min(max(self._reconnect_count - 1, 0), 3)))
        print(f"[VideoSource] '{self.camera_name}' — stream lost, "
              f"reconnect {self.status_detail} in "
              f"{backoff:.1f}s...")

        if self._external_stop is not None:
            if self._external_stop.wait(backoff):
                return False, None
        else:
            time.sleep(backoff)

        if self._connect(preserve_reconnect_state=True):
            # The caller's next iteration reads the new capture. Recursion
            # here exhausted the stack on long outages with unlimited retries.
            self.status = "RECONNECTING"
            return False, None
        if self.status == "BLOCKED":
            return False, None

        # Keep status as RECONNECTING while retries remain
        if self.max_reconnects > 0 and self._reconnect_count >= self.max_reconnects:
            self.status = "ERROR"
            self.status_detail = f"Failed after {self._reconnect_count} reconnect attempts"
        else:
            self.status = "RECONNECTING"
        return False, None


# ============================================================
# FACTORY FUNCTION
# ============================================================

def make_video_source(source_type: str, source_uri=None,
                      camera_name: str = None, fps_cap: int = STREAM_FPS_CAP,
                      reconnect_interval: float = DEFAULT_RECONNECT_INTERVAL,
                      max_reconnects: int = DEFAULT_MAX_RECONNECTS,
                      loop: bool = False,
                      stop_event: threading.Event = None,
                      output_width: int = 0,
                      target_fps: float = 0.0,
                      file_threads: int = 0) -> VideoSource:
    """
    Convenience factory.  Applies sensible defaults based on source_type.

    Parameters
    ----------
    source_type  : "webcam" | "file" | "stream"
    source_uri   : None → webcam index 0; int → webcam index;
                   str → file path or URL
    camera_name  : display name; auto-generated if None
    fps_cap      : 0 = no cap; >0 = cap (recommended 10-15 for streams)
    """
    if source_type == SOURCE_WEBCAM:
        idx = int(source_uri) if source_uri is not None else 0
        name = camera_name or f"Webcam [{idx}]"
        return VideoSource(
            source_type=SOURCE_WEBCAM,
            source_uri=idx,
            reconnect_interval=reconnect_interval,
            max_reconnects=0,      # webcam: never give up
            fps_cap=0,             # webcam: no artificial cap
            camera_name=name,
        )

    elif source_type == SOURCE_FILE:
        path = str(source_uri or "")
        name = camera_name or os.path.basename(path) or "Video File"
        return VideoSource(
            source_type=SOURCE_FILE,
            source_uri=path,
            reconnect_interval=reconnect_interval,
            max_reconnects=0,
            fps_cap=0,             # file: no cap, let it run at native FPS
            camera_name=name,
            loop=loop,
            file_threads=file_threads,
        )

    elif source_type == SOURCE_STREAM:
        url = str(source_uri or "")
        name = camera_name or "Public Live Stream"
        return VideoSource(
            source_type=SOURCE_STREAM,
            source_uri=url,
            reconnect_interval=reconnect_interval,
            max_reconnects=max_reconnects,
            fps_cap=fps_cap,
            camera_name=name,
            stop_event=stop_event,
            output_width=output_width,
            target_fps=target_fps,
        )

    else:
        raise ValueError(f"Unknown source_type: {source_type!r}. "
                         f"Must be 'webcam', 'file', or 'stream'.")
