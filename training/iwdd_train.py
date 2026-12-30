"""Local IWDD development experiment. Only training groups receive gradients."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import time

import numpy as np
import torch
from torch.nn import functional as F

from garbage_monitoring.action_model import ActionHead, Trigger
from garbage_monitoring.video_features import HASHES, MODELS, VERSION, digest
from .iwdd_features import corpus, load, LOCK

SETTINGS = dict(seed=317,epochs=32,patience=7,batch=16,learning_rate=.0006,
                projection_lr=.00015,weight_decay=.02,radius=1.25,rank_weight=.5,
                offset_weight=.25,thresholds=[.35,.45,.55,.65,.75,.85,.90,.95,.98,.99],
                max_negative_alerts=2)
VARIANTS = ("appearance","motion")


def save_checkpoint(path, payload):
    tmp = path.with_suffix(".tmp")
    torch.save(payload,tmp)
    os.replace(tmp,path)


def features(rows,name,split,device):
    selected = [x for x in rows if x["split"]==split]
    data = [load(x,name) for x in selected]
    length = max(len(t) for t,_ in data)
    x = np.zeros((len(data),length,3072),np.float32)
    times = np.zeros((len(data),length,2),np.float64)
    mask = np.zeros((len(data),length),bool)
    for i,(t,v) in enumerate(data):
        if len(t)!=len(v) or not np.isfinite(v).all():
            raise ValueError("Invalid feature values")
        x[i,:len(t)] = v
        times[i,:len(t)] = t
        mask[i,:len(t)] = True
    return selected,times,torch.from_numpy(x).to(device),torch.from_numpy(mask).to(device)


def objective(scores,offsets,delta,mask,positive,cfg):
    # The label is an onset, not a dense interval. Supervise only nearby
    # windows on positives. Rank likely onsets against the rest of their clip.
    near = mask & (delta.abs()<=cfg["radius"])
    w = torch.exp(-.5*(delta/.8)**2)*near
    w = w/w.sum(1,keepdim=True).clamp_min(1e-6)
    masked = scores.masked_fill(~mask,-1e4)
    rank = -(w*F.log_softmax(masked,dim=1)).sum(1)
    loc = (w*F.smooth_l1_loss(offsets,delta,reduction="none")).sum(1)
    pos = (w*F.softplus(-scores)).sum(1)+cfg["rank_weight"]*rank+cfg["offset_weight"]*loc
    if cfg.get("onset_rank"):
        # A much earlier response suppresses the labeled onset in the online
        # decoder. Learn the ordering without inventing dense negative labels.
        before = mask & (delta>3)
        previous = scores.masked_fill(~before,-1e4).amax(1)
        pos = pos + .6*F.softplus(1.5+previous-(scores*w).sum(1))
    if cfg.get("localize"):
        # Penalize the strongest off-time response on either side of the
        # annotated onset. Exclude the uncertain shoulders from the margin.
        far = mask & (delta.abs() > 3)
        rival = scores.masked_fill(~far, -1e4).amax(1)
        pos = pos + .6*F.softplus(1.5+rival-(scores*w).sum(1))
    # Every normal clip contributes its most confusing window and mean loss.
    neg = .55*F.softplus(masked.amax(1))+.45*(F.softplus(scores)*mask).sum(1)/mask.sum(1).clamp_min(1)
    valid = torch.where(positive,near.any(1),mask.any(1))
    return (torch.where(positive,pos,neg)*valid).sum()/valid.sum().clamp_min(1)


def event_metrics(rows,predictions):
    counts = Counter()
    latency = []
    negative = 0
    for row,events in zip(rows,predictions,strict=True):
        pos = row["onset"]>=0
        matches = [e for e in events if pos and abs(e["release"]-row["onset"])<=2]
        tp = int(bool(matches))
        if tp:
            latency.append(matches[0]["time"]-row["onset"])
        if not pos:
            negative += row["seconds"]
        counts.update(tp=tp,fp=len(events)-tp,fn=int(pos)-tp,
                      negative_alerts=len(events) if not pos else 0,
                      duplicates=max(0,len(matches)-1),clip_tp=int(pos and bool(events)),
                      static_tp=int(row["event"]=="static dumping")*tp,
                      dynamic_tp=int(row["event"]=="dynamic dumping")*tp,
                      night_tp=int(row["day"]=="night")*tp)
    hit,fp,fn = [counts[k] for k in ("tp","fp","fn")]
    return dict(counts,precision=hit/(hit+fp) if hit+fp else None,
                recall=hit/max(1,hit+fn),f1=2*hit/max(1,2*hit+fp+fn),
                negative_seconds=negative,negative_per_hour=counts["negative_alerts"]*3600/negative if negative else None,
                latency_p50_p95_s=np.percentile(latency,[50,95]).tolist() if latency else None)


def key(metrics,cfg):
    # Prefer a constrained operating point over high-recall alert floods.
    return (metrics["negative_alerts"]<=cfg["max_negative_alerts"],metrics["f1"],
            -metrics["negative_alerts"],-metrics["fp"])


def decode(times,probs,offsets,threshold):
    result = []
    for t,p,d in zip(times,probs,offsets,strict=True):
        trigger = Trigger(threshold)
        events = []
        for (center,now),score,offset in zip(t,p,d,strict=True):
            if not now:
                break
            release = trigger.step(float(center),float(now),float(score),float(offset))
            if release is not None:
                events.append(dict(release=release,time=float(now),score=float(score)))
        result.append(events)
    return result


@torch.no_grad()
def predict(head,dev):
    head.eval()
    _,_,x,mask = dev
    p = torch.zeros_like(mask,dtype=torch.float32)
    d = torch.zeros_like(p)
    if head.variant=="context":
        logits,offsets = head(x)
        return logits.sigmoid().cpu().numpy(),offsets.cpu().numpy()
    logits,offsets = head(x[mask])
    p[mask] = logits.sigmoid()
    d[mask] = offsets
    return p.cpu().numpy(),d.cpu().numpy()


@torch.no_grad()
def validation_loss(head, dev, cfg):
    rows, times, x, mask = dev
    head.eval()
    labels = torch.tensor([r["onset"] for r in rows], device=x.device)
    centers = torch.tensor(times[:, :, 0], dtype=torch.float32, device=x.device)
    return float(objective(*head(x), labels[:, None]-centers, mask, labels >= 0, cfg))


def fit(name,variant,train,dev,out,cfg,*,alternate=None):
    start = time.monotonic()
    seed = cfg["seed"]
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    samples,times,x,mask = train
    labels = torch.tensor([r["onset"] for r in samples],device=x.device)
    positive = labels>=0
    delta = labels[:,None]-torch.tensor(times[:,:,0],dtype=torch.float32,device=x.device)
    support = (mask & (delta.abs()<=cfg["radius"])).any(1)
    supervised = dict(positives=int((positive & support).sum()),
                      negatives=int((~positive & mask.any(1)).sum()),
                      no_onset_window=int((positive & ~support).sum()),
                      no_normal_window=int((~positive & ~mask.any(1)).sum()))
    head = ActionHead(variant).to(x.device)
    sha = HASHES[name]
    path = MODELS/f"{name}-{sha[:8]}.pth"
    if digest(path)!=sha:
        raise ValueError("Backbone changed")
    weights = torch.load(path,map_location="cpu",weights_only=True)
    head.kinetics.load_state_dict({k:weights["fc."+k] for k in ("weight","bias")})
    del weights
    if alternate is not None and alternate.shape != x.shape:
        raise ValueError("Unaligned training views")
    sd,mean = torch.std_mean(x[mask] if alternate is None else
                             torch.cat((x[mask], alternate[mask])), dim=0)
    head.mean.copy_(mean)
    head.scale.copy_(sd.clamp_min(.01))
    initial = head.kinetics.weight.detach().clone()
    optimizer = torch.optim.AdamW([
        dict(params=head.kinetics.parameters(),lr=cfg["projection_lr"]),
        dict(params=list(head.mix.parameters())+list(head.output.parameters()),lr=cfg["learning_rate"])
    ],weight_decay=cfg["weight_decay"])
    best = None
    history = []
    prefix = f"{name}_{variant}"
    for epoch in range(1,cfg["epochs"]+1):
        head.train()
        losses = []
        for idx in torch.randperm(len(samples),device=x.device).split(cfg["batch"]):
            optimizer.zero_grad(set_to_none=True)
            batch = x[idx]
            if alternate is not None:
                # Use a single interpolation weight per sequence. Frame-wise
                # switching would create artificial motion across windows.
                alpha = torch.rand((len(idx), 1, 1), device=x.device)
                batch = torch.lerp(batch, alternate[idx], alpha)
            scores,offsets = head(batch)
            loss = objective(scores,offsets,delta[idx],mask[idx],positive[idx],cfg)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(),2.,error_if_nonfinite=True)
            optimizer.step()
            losses.append(loss.detach())
        probs,offset = predict(head,dev)
        grid = []
        for th in cfg["thresholds"]:
            events = decode(dev[1],probs,offset,th)
            grid.append(dict(event_metrics(dev[0],events),threshold=th))
        choice = max(grid,key=lambda m:key(m,cfg))
        record = dict(epoch=epoch,train_loss=float(torch.stack(losses).mean()),**choice)
        if cfg.get("log_validation_loss"):
            record["validation_loss"] = validation_loss(head,dev,cfg)
        history.append(dict(record,grid=grid))
        improved = best is None or key(choice,cfg)>key(best,cfg)
        if improved:
            best = record
            checkpoint = dict(version=VERSION,name=name,sha256=sha,variant=variant,
                              state=head.state_dict(),threshold=best["threshold"],epoch=epoch,
                              projection_change=float((initial-head.kinetics.weight).norm().detach()))
            if "feature_view" in cfg:
                checkpoint["version"] = cfg["feature_view"]
            save_checkpoint(out/(prefix+".pt"),checkpoint)
            print(prefix,epoch,round(record["train_loss"],4),choice["tp"],choice["fp"],
                  round(choice["f1"],4),choice["threshold"],flush=True)
        if epoch-best["epoch"]>=cfg["patience"]:
            break
    (out/(prefix+".history.json")).write_text(json.dumps(history,indent=1))
    file = out/(prefix+".pt")
    checkpoint = torch.load(file,map_location=x.device,weights_only=True)
    head.load_state_dict(checkpoint["state"])
    p,d = predict(head,dev)
    events = decode(dev[1],p,d,best["threshold"])
    if event_metrics(dev[0],events)["f1"]!=best["f1"]:
        raise RuntimeError("Checkpoint failed round trip")
    (out/(prefix+".events.json")).write_text(json.dumps(dict(zip([r["stem"] for r in dev[0]],events)),indent=1))
    return dict(best,name=name,variant=variant,file=file.name,sha256=digest(file),
                trained_epochs=epoch,seconds=round(time.monotonic()-start,2),supervised=supervised,
                projection_change=checkpoint["projection_change"],
                trainable=sum(p.numel() for p in head.parameters()))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("--device",default="cuda:0")
    p.add_argument("--onset-rank",action="store_true",help="Compare temporal context and earlier-response ranking")
    p.add_argument("--localize", action="store_true",
                   help="Rank onset over both early and late peaks, constrain normal alerts")
    args = p.parse_args()
    if args.localize and args.onset_rank:
        p.error("Choose one ranking objective")
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32 = False
    args.out.mkdir(parents=True,exist_ok=False)
    rows = corpus()
    cfg = dict(SETTINGS,version=VERSION,backbones=HASHES,manifest_lock=digest(LOCK))
    if args.onset_rank:
        cfg.update(onset_rank=True)
    if args.localize:
        cfg.update(localize=True, max_negative_alerts=0,
                   thresholds=[.5,.65,.75,.80,.85,.875,.90,.925,.95,.975,.99,.995,.999])
    (args.out/"settings.json").write_text(json.dumps(cfg,indent=2))
    results = []
    for name in HASHES:
        train = features(rows,name,"train",args.device)
        dev = features(rows,name,"validation",args.device)
        for variant in (("motion","context") if args.onset_rank or args.localize else VARIANTS):
            results.append(fit(name,variant,train,dev,args.out,cfg))
        del train,dev
    best = max(results,key=lambda m:key(m,cfg))
    report = dict(candidates=results,selected=best,peak_gpu_mib=torch.cuda.max_memory_allocated()/2**20)
    (args.out/"selection.json").write_text(json.dumps(report,indent=2))
    print("selected",best)


if __name__=="__main__":
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG",":4096:8")
    main()
