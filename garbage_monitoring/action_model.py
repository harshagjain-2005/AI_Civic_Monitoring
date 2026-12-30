"""Parameter-efficient IWDD transfer head and a causal review trigger."""
import math
import torch
from torch import nn


class ActionHead(nn.Module):
    """Adapt Kinetics classifier features and optionally use layer 3/4 motion."""
    def __init__(self, variant):
        super().__init__()
        if variant not in ("appearance","motion","context"):
            raise ValueError("Unknown video head")
        self.variant = variant
        self.kinetics = nn.Linear(512,400)
        self.register_buffer("mean",torch.zeros(3072))
        self.register_buffer("scale",torch.ones(3072))
        n = 512 if variant=="appearance" else 3072
        self.n = n
        if variant=="context":
            n *= 2
        self.mix = nn.Sequential(nn.Dropout(.32), nn.Linear(400+n,96),
                                 nn.LayerNorm(96), nn.GELU(),nn.Dropout(.25))
        self.output = nn.Linear(96,2)

    def forward(self,x):
        semantics = self.kinetics(x[...,:512])
        semantics = nn.functional.layer_norm(semantics,(400,))
        z = ((x[...,:self.n]-self.mean[:self.n])/self.scale[:self.n]).clamp(-5,5)
        if self.variant=="context":
            # Causal contrast with up to four previous windows of this stream.
            if z.ndim!=3:
                raise ValueError("Context requires a sequence")
            positions = torch.arange(z.shape[1],device=z.device)
            prefix = nn.functional.pad(z.cumsum(1),(0,0,1,0))
            start = (positions-4).clamp_min(0)
            avg = (prefix[:,positions]-prefix[:,start])/(positions-start).clamp_min(1)[None,:,None]
            diff = (z-avg)*(positions>0)[None,:,None]
            z = torch.cat([z,diff],-1)
        v = self.output(self.mix(torch.cat([semantics,z],dim=-1)))
        return v[...,0],v[...,1].tanh()*1.2


class Trigger:
    """Emit at most once per excursion, rearming after calm and cooldown."""
    def __init__(self,threshold):
        if not 0<threshold<1:
            raise ValueError("Invalid review threshold")
        self.threshold = threshold
        self.last = -math.inf
        self.calm = 0
        self.armed = True

    def step(self,center,now,score,offset):
        if not all(math.isfinite(v) for v in (center,now,score,offset)):
            raise ValueError("Non-finite action prediction")
        if not self.armed:
            self.calm = self.calm+1 if score<self.threshold*.6 else 0
            if self.calm>=3 and now-self.last>=15:
                self.armed = True
            return None
        if score<self.threshold:
            return None
        self.disarm(now)
        return min(center+offset,now-.3)

    def disarm(self, now):
        self.last = now
        self.armed = False
        self.calm = 0
