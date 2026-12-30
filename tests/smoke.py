"""Offline component check. Run with python -B -m tests.smoke from the repository root."""
import argparse
import os
from pathlib import Path
import re
import secrets
import tempfile
from unittest.mock import patch

from backend.paths import FRONTEND
from evaluation.garbage.replay import isolate, replay
from garbage_monitoring.vision import WasteDetector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=Path("videos/garbage_throwing.mp4"))
    args = parser.parse_args()
    path = args.video.resolve(strict=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        isolate(root, "shadow")
        os.environ["CIVICGUARD_GARBAGE_DEVICE"] = "cpu"
        from backend import dashboard as dp
        from backend.video_source import make_video_source, SOURCE_FILE
        import dashboard_pro

        assert dp is dashboard_pro and dp.models_loaded, dp.model_load_error
        assert Path(dp.disposal.path).is_relative_to(root)
        assert Path(dp.auth.get_auth_db_path()).is_relative_to(root)
        try:
            with make_video_source(SOURCE_FILE, str(path)) as stream:
                ok, frame = stream.read()
                assert ok and frame.size
                print("VideoSource decoded", frame.shape)
            calls = []
            associate = WasteDetector.associate

            def observe(detector, *args, **kwargs):
                result = associate(detector, *args, **kwargs)
                calls.append(type(detector.tracker).__name__)
                return result

            with patch.object(WasteDetector, "associate", observe):
                result = replay(dp, path, limit=6, cid="smoke")
            assert result["frames"] == 6 and calls == ["BYTETracker"] * 6, calls
            print("Detector pair and ByteTrack completed", len(calls), "frames")

            password = secrets.token_urlsafe(24) + "Aa2"
            admin, error = dp.auth.create_user("smoke_admin", password, "admin")
            assert admin, error
            client = dp.app.test_client()
            login = client.get("/login").get_data(as_text=True)
            token = re.search(r'name="csrf_token"\s+value="([^"]+)"', login)[1]
            response = client.post("/login", data=dict(username="smoke_admin", password=password,
                                                        csrf_token=token))
            assert response.status_code in (302, 303)
            for url in ("/", "/admin/disposal", "/admin/users", "/api/status", "/api/me",
                        "/api/cameras", "/api/events", "/api/analytics/timeline"):
                response = client.get(url)
                assert response.status_code == 200, (url, response.status_code)
                if url.startswith("/api/"):
                    assert response.is_json, url
            files = [f for f in (FRONTEND / "static").rglob("*") if f.is_file()]
            for f in files:
                with client.get("/" + f.relative_to(FRONTEND).as_posix()) as response:
                    assert response.status_code == 200 and response.data == f.read_bytes(), f
            for name in dp.app.jinja_env.list_templates():
                dp.app.jinja_env.get_template(name)
            print("Login, pages, APIs, Jinja templates and", len(files), "assets passed")
        finally:
            dp.camera_manager.stop_all()


if __name__ == "__main__":
    main()
