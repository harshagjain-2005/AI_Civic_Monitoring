"""Non-invasive timing hooks for the isolated CDP runner only."""
import json
import threading
import time
import cv2
import psutil
from backend.video_source import VideoSource


class PlaybackProbe:
    def __init__(self, dp, root):
        self.root = root
        self.samples = []
        self.frames = {}
        self.stop = threading.Event()
        read, encode = VideoSource.read, cv2.imencode
        local = threading.local()

        def timed_read(source):
            name = threading.current_thread().name
            start = time.time()
            result = read(source)
            if name.startswith("camera-worker-") and result[0]:
                cid = name.removeprefix("camera-worker-")
                pipe = dp.camera_manager._pipelines[cid]
                now = time.time()
                local.row = [round(now*1000),source.media_seconds,pipe.mode,round((now-start)*1000,3),0,0]
                self.frames.setdefault(cid,{})[pipe.frame_seq+1] = local.row
            return result

        def timed_encode(*args,**kwargs):
            start = time.perf_counter()
            result = encode(*args,**kwargs)
            if hasattr(local,"row"):
                local.row[4] += round(1000*(time.perf_counter()-start),3)
                local.row[5] = round(time.time()*1000)
            return result

        VideoSource.read, cv2.imencode = timed_read, timed_encode
        self.thread = threading.Thread(target=self.monitor,daemon=True)
        self.thread.start()

    def monitor(self):
        process=psutil.Process()
        while not self.stop.wait(1):
            rss = process.memory_info().rss
            children = 0
            for child in process.children(recursive=True):
                try:
                    children += child.memory_info().rss
                except psutil.Error:
                    pass
            self.samples.append([time.time(),rss,children])

    def finish(self):
        self.stop.set()
        self.thread.join()
        (self.root/"decode.json").write_text(json.dumps(dict(frames=self.frames,memory=self.samples)))

