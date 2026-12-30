"""Offline six-clip browser regression with isolated state. Run python -m tests.zone_browser."""
from pathlib import Path
import argparse
import json
import logging
import secrets
import subprocess
import tempfile
import threading

from werkzeug.serving import make_server
from evaluation.garbage.replay import isolate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("outputs/reliability/browser"))
    out = parser.parse_args().out
    if not out.resolve().is_relative_to(Path("outputs").resolve()):
        raise ValueError("Use a directory under outputs/")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        isolate(root, "shadow")
        from tests.demo_zones import install
        install(root, crossing=True)
        registry = root/"config/cameras.json"
        cfg = json.loads(registry.read_text(encoding="utf8"))
        cfg["cameras"] = [c for c in cfg["cameras"] if c.get("source_uri", "").startswith("videos/demo_videos/")]
        cfg["demo_streams"] = []
        assert len(cfg["cameras"]) == 6
        registry.write_text(json.dumps(cfg), encoding="utf8")
        from backend import dashboard as dp
        assert Path(dp.disposal.path).is_relative_to(root)
        password = secrets.token_urlsafe(24)+"Aa2"
        admin, error = dp.auth.create_user("trial_operator", password, "admin")
        assert admin, error
        dp.auth.save_user_wall_preferences(admin["id"], slots=[c["id"] for c in cfg["cameras"]])
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", 0, dp.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        out.mkdir(exist_ok=True, parents=True)
        try:
            subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")), str(server.server_port),
                            str(root/"chrome"), str(out)], input=password, text=True, check=True, timeout=180)
        finally:
            server.shutdown()
            dp.camera_manager.stop_all()


if __name__ == "__main__":
    main()
