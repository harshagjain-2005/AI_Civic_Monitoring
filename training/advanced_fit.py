"""Train the same causal runtime interface on scene-balanced, verified frozen features."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time

import numpy as np
import torch

from garbage_monitoring.action_model import ActionHead
from garbage_monitoring.video_features import digest, HASHES, LOCAL_VERSION
from training.iwdd_train import SETTINGS, objective, event_metrics, decode, key, save_checkpoint


def corpus(root):
    manifest=json.loads((root/"manifest.json").read_bytes())
    info=manifest["summary"]
    if (info["encoder"]!=HASHES["mc3_18"] or info["version"]!=LOCAL_VERSION or
        info["projection"]!=digest(root/"projection.pt")):
        raise ValueError("Incompatible encoder")
    groups={}
    seen=set()
    arrays={"train":[],"validation":[]}
    for row in manifest["records"]:
        split=row["split"]
        if (split not in arrays or groups.setdefault(row["group"],split)!=split or row["sha256"] in seen
                or row["file"]!=row["stem"]+".npz" or Path(row["file"]).name!=row["file"]):
            raise ValueError("Source, split or group leakage")
        seen.add(row["sha256"])
        src=root/row["file"]
        if digest(src)!=row["digest"]:
            raise ValueError("Cached feature checksum changed")
        with np.load(src,allow_pickle=False) as f:
            x,t=f["features"].astype(np.float32),f["times"]
        if (x.shape!=(row["windows"],2,3072) or t.shape!=(len(x),2) or not np.isfinite(x).all()
            or not np.isfinite(t).all() or np.any(np.diff(t[:,1])<=0) or np.any(t[:,0]>=t[:,1])
            or (row["onset"]<0)!=(row["event"]=="normal") or row["onset"]>row["seconds"]):
            raise ValueError("Invalid times, feature values or labels")
        arrays[split].append((row,x,t))
    if {k:len(v) for k,v in arrays.items()}!={"train":316,"validation":60}:
        raise ValueError("This experiment requires the original locked development cohort")
    return arrays


def pad(items):
    n=max(len(x) for _,x,_ in items)
    times=np.zeros((len(items),n,2))
    x=torch.zeros(len(items),n,2,3072)
    labels=torch.tensor([r["onset"] for r,_,_ in items],dtype=torch.float32)
    for i,(_,feat,t) in enumerate(items):
        times[i,:len(t)]=t
        x[i,:len(t)]=torch.from_numpy(feat)
    mask=torch.from_numpy(times[:,:,1]>0)
    delta=labels[:,None]-torch.tensor(times[:,:,0],dtype=torch.float32)
    return [r for r,_,_ in items],times,x,mask,delta,labels>=0


@torch.no_grad()
def evaluate(net,dev,device,cfg):
    net.eval()
    rows,t,x,mask,delta,positive=dev
    scores,offsets=net(x.mean(2).to(device))
    loss=objective(scores,offsets,delta.to(device),mask.to(device),positive.to(device),cfg)
    probs=scores.sigmoid().cpu().numpy()
    d=offsets.cpu().numpy()
    grid=[]
    for threshold in cfg["thresholds"]:
        metrics=event_metrics(rows,decode(t,probs,d,threshold))
        grid.append(dict(metrics,threshold=threshold))
    return float(loss),grid,probs,d


def write(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=1,allow_nan=False))
    os.replace(tmp,path)


def fit(root,out,mode,device,epochs=32,resume=False,stop_after=None):
    use_cuda=device.startswith("cuda")
    if use_cuda and not torch.cuda.is_available():
        raise RuntimeError("GPU required. Select a GPU runtime or choose CPU explicitly.")
    seed=317
    torch.manual_seed(seed)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32=False
    arrays=corpus(root)
    rows,t,x,mask,delta,positive=pad(arrays["train"])
    dev=pad(arrays["validation"])
    del arrays
    size=16 if not use_cuda else min(16,max(2,2*int(torch.cuda.mem_get_info()[0]/2**30)))
    cfg=dict(SETTINGS,mode=mode,epochs=epochs,batch=size,localize=True,device=device,
             manifest=digest(root/"manifest.json"),amp=use_cuda,seed=seed,
             thresholds=[.50,.65,.75,.80,.85,.875,.90,.925,.95,.975,.99,.995,.999],
             projection_lr=.0001,weight_decay=.04,learning_rate=.0006)
    if mode=="early":
        cfg.update(onset_rank=True,rank_weight=.35)
    counts=Counter(r["group"] for r in rows)
    weights=torch.tensor([counts[r["group"]]**(-.5) for r in rows])
    net=ActionHead("context")
    net.kinetics.load_state_dict(torch.load(root/"projection.pt",map_location="cpu",weights_only=True))
    sd,mean=torch.std_mean(x[mask].reshape(-1,3072),dim=0)
    net.mean.copy_(mean)
    net.scale.copy_(sd.clamp_min(.01))
    net=net.to(device)
    opt=torch.optim.AdamW([dict(params=net.kinetics.parameters(),lr=cfg["projection_lr"]),
                           dict(params=[*net.mix.parameters(),*net.output.parameters()],lr=cfg["learning_rate"])],
                          weight_decay=cfg["weight_decay"])
    schedule=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=epochs,eta_min=.00003)
    scaler=torch.amp.GradScaler("cuda",enabled=use_cuda)
    out.mkdir(parents=True,exist_ok=resume)
    export=out/"export"
    export.mkdir(exist_ok=resume)
    last=out/"resume.pt"
    history=[]
    best=None
    total=0.
    checkpoint=export/"iwdd_advanced.pt"
    if resume:
        data=torch.load(last,map_location=device,weights_only=True)
        size=data["cfg"]["batch"]
        if not 2<=size<=16:
            raise ValueError("Unexpected saved batch size")
        cfg["batch"]=size
        if cfg!=data["cfg"]:
            raise ValueError("Use the same dataset, batch and schedule to resume")
        net.load_state_dict(data["net"])
        opt.load_state_dict(data["opt"])
        schedule.load_state_dict(data["scheduler"])
        scaler.load_state_dict(data["scaler"])
        history,best,total=data["history"],data["best"],data["elapsed"]
        save_checkpoint(checkpoint,data["selected"])
    start=time.perf_counter()
    for epoch in range(len(history)+1,epochs+1):
        if best and epoch-1-best["epoch"]>=cfg["patience"]:
            break
        torch.manual_seed(seed+epoch)
        # One draw per clip in expectation. Reduce repeated-camera dominance.
        idx=torch.multinomial(weights,len(rows),replacement=True) if mode=="group" else torch.randperm(len(rows))
        net.train()
        losses=[]
        for batch in idx.split(size):
            n=int(mask[batch].sum(1).max())
            if not n:
                continue
            opt.zero_grad(set_to_none=True)
            raw=x[batch,:n].to(device)
            alpha=torch.rand((len(batch),1,1),device=device)*.7+.15
            mixed=torch.lerp(raw[:,:,0],raw[:,:,1],alpha)
            # Constant per-clip feature masking preserves motion order.
            keep=(torch.rand((len(batch),1,3072),device=device)>.12)
            mixed=torch.where(keep,mixed,net.mean)
            with torch.autocast("cuda",enabled=use_cuda):
                logits,offset=net(mixed)
            loss=objective(logits.float(),offset.float(),delta[batch,:n].to(device),
                           mask[batch,:n].to(device),positive[batch].to(device),cfg)
            if not torch.isfinite(loss):
                raise ValueError("Invalid loss")
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(),2.)
            scaler.step(opt)
            scaler.update()
            losses.append(loss.detach())
        schedule.step()
        val,grid,_,_=evaluate(net,dev,device,cfg)
        choice=max(grid,key=lambda r:key(r,cfg))
        row=dict(choice,epoch=epoch,validation_loss=val,train_loss=float(torch.stack(losses).mean()))
        history.append(dict(row,pr_grid=grid))
        if best is None or key(row,cfg)>key(best,cfg):
            best=row
            save_checkpoint(checkpoint,dict(version=LOCAL_VERSION+"-mixed",name="mc3_18",
                sha256=HASHES["mc3_18"],variant="context",state=net.state_dict(),epoch=epoch,
                threshold=choice["threshold"],training=cfg["manifest"]))
        save_checkpoint(last,dict(cfg=cfg,net=net.state_dict(),opt=opt.state_dict(),scaler=scaler.state_dict(),
            scheduler=schedule.state_dict(),history=history,best=best,elapsed=total+time.perf_counter()-start,
            selected=torch.load(checkpoint,map_location="cpu",weights_only=True)))
        print(epoch,row["tp"],row["fp"],round(row["f1"],4),round(val,4),flush=True)
        if stop_after==epoch:
            return
    chosen=torch.load(checkpoint,map_location=device,weights_only=True)
    net.load_state_dict(chosen["state"])
    _,grid,p,d=evaluate(net,dev,device,cfg)
    events=decode(dev[1],p,d,chosen["threshold"])
    if event_metrics(dev[0],events)["f1"]!=best["f1"]:
        raise RuntimeError("Reloaded predictions disagree")
    result=dict(best=best,stopped=len(history),settings=cfg,sha256=digest(checkpoint),
                wall_s=total+time.perf_counter()-start,torch=str(torch.__version__),
                peak_mib=torch.cuda.max_memory_allocated()/2**20 if use_cuda else 0,
                hardware=torch.cuda.get_device_name() if use_cuda else "CPU",parameters=sum(v.numel() for v in net.parameters()))
    write(export/"history.json",history)
    write(export/"result.json",result)
    write(export/"events.json",dict(zip([r["stem"] for r in dev[0]],events)))
    print(result,flush=True)


if __name__=="__main__":
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG",":4096:8")
    parser=argparse.ArgumentParser()
    parser.add_argument("dataset",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--device",default="cuda:0")
    parser.add_argument("--mode",choices=["group","early"],default="group")
    parser.add_argument("--epochs",type=int,default=32)
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--stop-after",type=int)
    args=parser.parse_args()
    fit(args.dataset,args.out,args.mode,args.device,args.epochs,args.resume,args.stop_after)

