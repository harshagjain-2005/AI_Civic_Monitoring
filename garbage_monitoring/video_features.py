"""Causal 16-frame Kinetics features shared by training and optional replay."""
from collections import deque
import hashlib
from pathlib import Path

import cv2
import numpy as np

MODELS = Path(__file__).resolve().parents[1]/"models"/"garbage_monitoring"
HASHES = {
    "r3d_18": "b3b3357ead25631ec9c57362ff2128a92d0427e01e2cd184951a44380c3f2e9d",
    "mc3_18": "a90a0ba35ca1242d15b77511ff28bfb29cc596988b5ea36081042f8e2f54212b",
}
VERSION = "k400-rgb112-5hz-16x4-v1"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


class Window:
    def __init__(self):
        self.frames = deque(maxlen=16)
        self.due = None
        self.count = 0
        self.last = None

    def push(self, now, frame):
        if self.last is not None and (now<self.last or now-self.last>.75):
            self.__init__()
        self.last = now
        if self.due is None:
            self.due = now
        if now+1e-6 < self.due:
            return None
        self.due = max(self.due+.2, now+.10)
        rgb = cv2.cvtColor(cv2.resize(frame,(112,112),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
        self.frames.append((now,rgb))
        self.count += 1
        if self.count<16 or self.count%4:
            return None
        return (self.frames[0][0]+now)/2, np.stack([im for _,im in self.frames])


class Encoder:
    def __init__(self, name, device):
        import torch
        from torchvision.models import video
        sha = HASHES[name]
        path = MODELS/f"{name}-{sha[:8]}.pth"
        if digest(path)!=sha:
            raise ValueError("Kinetics checkpoint integrity failure")
        net = getattr(video,name)(weights=None)
        net.load_state_dict(torch.load(path,map_location="cpu",weights_only=True),strict=True)
        self.net = net.eval().requires_grad_(False).to(device)
        self.device = torch.device(device)
        self.mean = torch.tensor([.43216,.394666,.37645],device=device).view(1,3,1,1,1)
        self.std = torch.tensor([.22803,.22145,.216989],device=device).view(1,3,1,1,1)

    def encode(self, windows):
        import torch
        with torch.inference_mode():
            x = torch.from_numpy(np.asarray(windows)).to(self.device).permute(0,4,1,2,3)
            x = (x.float()/255-self.mean)/self.std
            with torch.autocast("cuda",enabled=self.device.type=="cuda"):
                n = self.net
                x = n.layer3(n.layer2(n.layer1(n.stem(x))))
                end = n.layer4(x)
                # Retain order, motion and spatial outliers lost by global pooling.
                maps = []
                for z in (end,x):
                    z = z.float()
                    avg = z.mean((-1,-2))
                    diff = (z[:,:,1:]-z[:,:,:-1]).abs()
                    maps.extend([avg.mean(2),avg[:,:,-1]-avg[:,:,0],
                                 diff.mean((2,3,4)),diff.amax((2,3,4))])
                features = torch.cat(maps,1)
            return features.cpu().numpy()


LOCAL_VERSION = "mc3-224-motion-crop112-v1"


def local_view(frames):
    """Keep an identical crop across 16 frames. Suppress noise and isolated flashes."""
    gray = np.stack([cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (56, 56),
                                interpolation=cv2.INTER_AREA) for f in frames])
    diff = np.abs(np.diff(gray.astype(np.int16), axis=0))
    motion = np.clip(diff-12, 0, 40).sum(axis=0, dtype=np.float32)
    if motion.max() == 0:
        x = y = 28
    else:
        density = cv2.GaussianBlur(motion, (27, 27), 6, borderType=cv2.BORDER_CONSTANT)
        _, _, _, (x, y) = cv2.minMaxLoc(density)
    left, top = [int(np.clip(v*4-54, 0, 112)) for v in (x, y)]
    return np.stack([im[top:top+112, left:left+112] for im in frames]), (left, top)


def detail_frame(frame):
    small = cv2.resize(frame, (224, 224), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
