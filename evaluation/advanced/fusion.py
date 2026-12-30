"""Compare equal-weight late fusion on locked development traces only."""
import json
from pathlib import Path

import numpy as np
import torch
from garbage_monitoring.action_model import ActionHead
from training.advanced_fit import corpus, pad
from training.iwdd_train import decode, event_metrics

ROOT = Path("outputs/advanced")


@torch.no_grad()
def compare():
    torch.set_num_threads(2)
    rows,times,x,mask,*_ = pad(corpus(ROOT/"temporal")["validation"])
    views = {}
    for name,base in [("global","scores"),("mixed","mixed")]:
        data = json.loads(Path(f"outputs/stage3/temporal/{base}.json").read_bytes())
        if name=="mixed":
            data=data["scores"]
        y=np.zeros((*mask.shape,2))
        for i,row in enumerate(rows):
            trace=np.array(data[row["stem"]])
            if len(trace):
                np.testing.assert_allclose(times[i,mask[i]],trace[:,:2],atol=.001)
                y[i,mask[i]]=trace[:,2:]
        views[name]=y
    for name in ("group","early"):
        payload=torch.load(ROOT/name/"export/iwdd_advanced.pt",map_location="cpu",weights_only=True)
        net=ActionHead("context")
        net.load_state_dict(payload["state"])
        l,d=net.eval()(x.mean(2))
        views[name]=np.stack((l.sigmoid().numpy(),d.numpy()),axis=2)
    results=[]
    for names in [("mixed",),("global","mixed"),("mixed","group"),("mixed","early"),
                  ("global","mixed","group","early")]:
        joint=np.stack([views[key] for key in names])
        for scheme in ["mean","logit"]:
            p=joint[...,0].clip(1e-6,1-1e-6)
            scores=p.mean(0) if scheme=="mean" else 1/(1+np.exp(np.log((1-p)/p).mean(0)))
            offsets=joint[...,1].mean(0)
            grid=[]
            for threshold in [.65,.75,.80,.85,.875,.90,.925,.95,.975,.99,.995,.999]:
                m=event_metrics(rows,decode(times,scores,offsets,threshold))
                grid.append(dict(m,threshold=threshold))
            best=max(grid,key=lambda a:(a["negative_alerts"]<=2,a["f1"],-a["fp"]))
            print(names,scheme,best["threshold"],best["tp"],best["fp"],best["negative_alerts"],round(best["f1"],4))
            results.append(dict(heads=names,scheme=scheme,grid=grid,best=best))
    (ROOT/"fusion.json").write_text(json.dumps(results,indent=1))


if __name__=="__main__":
    compare()
