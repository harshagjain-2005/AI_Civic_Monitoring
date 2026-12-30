"""Identify likely repeat views using structural correlation and geometric matches."""
from itertools import combinations
import json

import cv2
import numpy as np

from .iwdd_download import ROOT


def features(im, sift):
    # Ignore borders, where timestamps and branding are common.
    crop = im[20:-20, 22:-22].copy()
    kp, desc = sift.detectAndCompute(crop, None)
    pts = np.float32([k.pt for k in kp])
    if desc is None:
        desc = np.empty((0,128), np.float32)
    return pts, desc


def corr(ims):
    x = np.float32(ims).reshape(len(ims), -1)
    x -= x.mean(axis=1, keepdims=True)
    x /= np.maximum(1e-5, np.linalg.norm(x, axis=1, keepdims=True))
    return x @ x.T


def matches(a, b, matcher):
    xy, u = a
    st, v = b
    if min(len(u),len(v)) < 6:
        return 0
    pairs = [p for p,q in matcher.knnMatch(u,v,k=2) if p.distance < .76*q.distance]
    if len(pairs)<6:
        return 0
    src = xy[[p.queryIdx for p in pairs]]
    dst = st[[p.trainIdx for p in pairs]]
    mat, mask = cv2.estimateAffinePartial2D(src,dst,ransacReprojThreshold=3)
    if mat is None or not .35 < np.linalg.norm(mat[0,:2]) < 3:
        return 0
    inliers = src[mask.ravel()>0]
    if len(inliers)<6 or np.linalg.norm(np.ptp(inliers,axis=0)) < 44:
        return 0
    return len(inliers)


def find(root):
    cv2.setNumThreads(1)
    cv2.setRNGSeed(13)
    ids = list(range(1,501))
    ims = [np.load(root/"audit"/f"vid{i:04}.npz")["median"] for i in ids]
    low = [cv2.resize(i[20:-20,22:-22],(80,44),interpolation=cv2.INTER_AREA) for i in ims]
    high = [x.astype(np.float32)-cv2.GaussianBlur(x,(7,7),2) for x in low]
    gray, detail = corr(low), corr(high)
    sift = cv2.SIFT_create(nfeatures=250,contrastThreshold=.025)
    feats = [features(im,sift) for im in ims]
    # Use global nearest neighbours to shortlist pairs with large zoom/lighting differences.
    index = cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=40))
    valid = [i for i,(_,x) in enumerate(feats) if len(x)]
    index.add([feats[i][1] for i in valid])
    index.train()
    candidates = set()
    for i,(_,desc) in enumerate(feats):
        for scores in (gray[i],detail[i]):
            candidates.update(tuple(sorted((i,int(j)))) for j in np.argsort(scores)[-8:] if i!=j)
        votes = np.zeros(len(ids),int)
        if len(desc):
            for group in index.knnMatch(desc,k=5):
                for j in {valid[m.imgIdx] for m in group} - {i}:
                    votes[j] += 1
            candidates.update(tuple(sorted((i,int(j)))) for j in np.where(votes>=7)[0])
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    edges = []
    for i,j in combinations(range(len(ids)),2):
        g,e = gray[i,j],detail[i,j]
        count = matches(feats[i],feats[j],matcher) if (i,j) in candidates else 0
        if count or g>.82 or e>.39 or (g>.60 and e>.22):
            edges.append([ids[i],ids[j],count,round(float(g),4),round(float(e),4)])
    (root/"edges.json").write_text(json.dumps(edges,indent=1))
    print(len(edges),"likely repeat-view links")


def groups(edges, manual=()):
    parent = {i:i for i in range(1,501)}
    def group(i):
        while parent[i]!=i:
            i=parent[i]
        return i
    for i,j,*_ in [*edges,*manual]:
        a,b = group(i),group(j)
        parent[max(a,b)] = min(a,b)
    return {i:group(i) for i in parent}


def contact(root, mapping):
    # Only public training footage is eligible for visual inspection.
    order = sorted((mapping[int(p.stem[3:])],p.stem) for p in (root/"train"/"videos").glob("*.mp4"))
    for sheet in range(4):
        rows = []
        for k in range(10):
            cells = []
            start = 100*sheet+10*k
            for g,stem in order[start:start+10]:
                cell = cv2.resize(np.load(root/"audit"/(stem+".npz"))["median"], (144,81))
                cv2.rectangle(cell,(0,0),(58,14),0,-1)
                cv2.putText(cell,f"{int(stem[3:])}/{g}",(1,11),0,.36,255,1,cv2.LINE_AA)
                cells.append(cell)
            rows.append(np.hstack(cells))
        cv2.imwrite(str(root/f"train{sheet}.jpg"),np.vstack(rows))


if __name__=="__main__":
    find(ROOT)
    contact(ROOT,groups(json.loads((ROOT/"edges.json").read_text())))
