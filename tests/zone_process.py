"""Run isolated multi-process writer contention and lazy worker refresh."""
from multiprocessing import get_context
from pathlib import Path
import statistics
import tempfile
import time

from evaluation.garbage.replay import isolate


def worker(channel, barrier):
    from backend import dashboard as app
    from backend.zones import new_zone, now
    channel.send("ready")
    while True:
        message = channel.recv()
        if message is None:
            app.camera_manager.stop_all()
            return
        name, revision, action = message
        if action == "watch":
            channel.send("watching")
            end = time.perf_counter() + 12
            while time.perf_counter() < end:
                view = app.get_zones_for_camera(name, 640, 480)
                if view["revision"] == revision:
                    channel.send((time.perf_counter(), len(view["regions"]),
                                  bool(app.disposal.policies.get(name, {}).get("monitored_zones"))))
                    break
                time.sleep(.01)
            else:
                raise TimeoutError("Worker did not observe revision")
            continue
        rows = [new_zone(name, "monitored_zones", [[0,0],[1,0],[1,1]], 1, now())]
        if action == "disable":
            rows[0]["enabled"] = False
        if action == "delete":
            rows.clear()
        if action == "race":
            barrier.wait(timeout=10)
        start = time.perf_counter()
        try:
            app._commit_zones(name, dict(zones=rows, revision=revision))
            channel.send(("ok", start))
        except app.ZoneConflict:
            channel.send(("conflict", start))


def main():
    context = get_context("spawn")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        isolate(Path(temp), "shadow")
        pairs = [context.Pipe() for _ in range(2)]
        barrier = context.Barrier(2)
        workers = [context.Process(target=worker, args=(child, barrier)) for _, child in pairs]
        a, b = [parent for parent, _ in pairs]
        for proc in workers:
            proc.start()
        try:
            for conn, child in pairs:
                child.close()
                assert conn.poll(120) and conn.recv() == "ready"
            for other, expected in [("north", ["ok","ok"]), ("same", ["conflict","ok"])]:
                a.send(("same" if other=="same" else "south", 0, "race"))
                b.send((other, 0, "race"))
                assert sorted([a.recv()[0], b.recv()[0]]) == expected
            print("PASS two writers, unrelated saves retained, one stale edit rejected")
            times = []
            for rev, op in enumerate(["enable","disable","enable","delete"]*3):
                b.send(("watch", rev+1, "watch"))
                assert b.recv() == "watching"
                a.send(("watch", rev, op))
                status, sent = a.recv()
                assert status == "ok"
                arrived, count, active = b.recv()
                assert count == int(op == "enable") and active == (op == "enable")
                times.append(round((arrived-sent)*1000, 2))
            print("PASS submit to observed ms", times, "median", statistics.median(times))
            from backend import dashboard as app
            assert all(app.has_camera_zones(c) for c in ("north","south","same"))
            assert not app.has_camera_zones("watch")
            app.camera_manager.stop_all()
            print("PASS third process, fresh load including deletion")
        finally:
            for conn in (a,b):
                conn.send(None)
            for proc in workers:
                proc.join(10)
                if proc.is_alive():
                    proc.terminate()
                    proc.join()
                assert proc.exitcode == 0


if __name__ == "__main__":
    main()
