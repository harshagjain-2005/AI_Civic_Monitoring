"""Fair synchronous CUDA submissions for the two registered AI slots.

Only stateless detection is shared. Each slot still runs its own Ultralytics
ByteTrack callbacks and the existing per-camera waste tracker on its worker.
"""
from collections import Counter, deque
from concurrent.futures import Future
from threading import Condition
from types import SimpleNamespace
from weakref import WeakSet


class SlotInference:
    def __init__(self, waste, actor, wait=.012):
        self.models = {"waste": waste, "actor": actor}
        self.wait = wait
        self.condition = Condition()
        self.queue = deque()
        self.busy = False
        self.slots = WeakSet()
        self.counts = Counter()

    def pair(self):
        actor = SlotDetector(self, "actor")
        with self.condition:
            self.slots.add(actor)
        return SlotDetector(self, "waste"), actor, ""

    def predict(self, kind, frame, options):
        # One blocking request per camera. The FIFO head runs the batch on
        # its own worker. Never wait for an absent or slow peer indefinitely.
        key = (kind, frame.shape, frame.dtype, options)
        future = Future()
        with self.condition:
            self.queue.append((future, key, frame))
            self.condition.notify_all()
            self.condition.wait_for(lambda: future.done() or
                                    (not self.busy and self.queue[0][0] is future))
            if future.done():
                return future.result()
            self.busy = True
            if len(self.slots) > 1:
                self.condition.wait_for(lambda: len(self.queue) >= 2, self.wait)
            batch = [self.queue.popleft()]
            # Different shapes would change rectangular letterboxing. Never
            # mix resolutions, detector options or inspection crops.
            if self.queue and self.queue[0][1] == key:
                batch.append(self.queue.popleft())
        try:
            images = [item[2] for item in batch]
            results = [r.cpu() for r in self.models[kind].predict(images, **options)]
            if len(results) != len(batch):
                raise RuntimeError("Unexpected detector batch length")
            self.counts[kind, len(batch)] += 1
            for (reply, _, _), result in zip(batch, results):
                reply.set_result(result)
        except Exception as exc:
            for reply, _, _ in batch:
                reply.set_exception(exc)
        finally:
            with self.condition:
                self.busy = False
                self.condition.notify_all()
        return future.result()


class SlotDetector:
    def __init__(self, scheduler, kind):
        self.scheduler, self.kind = scheduler, kind
        model = scheduler.models[kind]
        self.names = model.names
        self.default_size = getattr(model, "overrides", {}).get("imgsz", 640)
        for attr in ("_civic_actor", "_civic_waste"):
            if attr in vars(model):
                setattr(self, attr, vars(model)[attr])
        self.predictor = None

    def predict(self, frame, **options):
        # Ultralytics reuses overrides on the next call. Explicitly reset the
        # input size after a parking or ROI request.
        options.setdefault("imgsz", self.default_size)
        return [self.scheduler.predict(self.kind, frame, options)]

    def track(self, frame, *, tracker, persist, **options):
        from ultralytics.trackers.track import on_predict_start, on_predict_postprocess_end
        if self.predictor is None:
            self.predictor = SimpleNamespace(
                args=SimpleNamespace(mode="track", task="detect", tracker=tracker),
                dataset=SimpleNamespace(mode="image", bs=1), device=options["device"])
        p = self.predictor
        on_predict_start(p, persist=persist)
        p.results = self.predict(frame, **options)
        on_predict_postprocess_end(p, persist=persist)
        return p.results
