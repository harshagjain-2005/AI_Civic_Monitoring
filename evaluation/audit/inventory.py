from pathlib import Path
from collections import Counter
from itertools import combinations
from hashlib import sha256
import json,zipfile
from PIL import Image
root=Path("datasets/garbage/litter.v1i.yolov8")
splits={}
for d in [root/"train",root/"valid",root/"test",Path("datasets/test"),Path("datasets/test_detection")]:
    files=list((d/"images").glob("*.*"))
    names={p.stem for p in files}
    dig={sha256(p.read_bytes()).digest() for p in files}
    splits[str(d)]=(dig,{n.split(".rf.")[0] for n in names})
    shapes=Counter()
    for f in files:
        with Image.open(f) as im:
            shapes[im.size]+=1
            im.verify()
    labels=list((d/"labels").glob("*.txt"))
    counts=Counter()
    classes=Counter()
    empty=bad=small=duplicates=mixed=0
    for f in labels:
        lines=list(filter(str.strip,f.read_text().splitlines()))
        empty+=not lines
        duplicates+=len(lines)-len(set(lines))
        kinds=set()
        for l in lines:
            c,*p=map(float,l.split())
            poly=len(p)!=4
            kinds.add(poly)
            counts["poly" if poly else "box"]+=1
            classes[int(c)]+=1
            if poly:
                x,y=p[::2],p[1::2]
                w,h=max(x)-min(x),max(y)-min(y)
                bounds=p
            else:
                x,y,w,h=p
                bounds=[x-w/2,x+w/2,y-h/2,y+h/2]
            small+=w*h<(.05**2)
            bad+=not (len(p)%2==0 and int(c)==c and 0<=c<8 and min(bounds)>=-1e-4 and max(bounds)<=1.0001 and w*h>0)
        mixed+=len(kinds)>1
    print(d,len(files),len(dig),len(labels),"diff",len(names^{p.stem for p in labels}),"formats",counts,"mixed",mixed,
          "empty",empty,"dup lines",duplicates,"bad",bad,"small",small,"instances",[classes[i] for i in range(8)],shapes.most_common(3))
for a,b in combinations(splits,2):
    print(a,b,"exact,stem intersections",[len(i&j) for i,j in zip(splits[a],splits[b])])
ev=json.loads(Path("logs/violation_history.json").read_text(encoding="utf8"))
print("history",len(ev),Counter(e.get("category") for e in ev),Counter(k for e in ev for k in e))
paths=[Path(e["evidence"]).resolve() for e in ev if e.get("evidence")]
pics=[p.resolve() for p in Path("evidence").rglob("*.jpg")]
print("jpg",Counter(p.parent.name for p in pics),"missing",len(set(paths)-set(pics)),"orphans",len(set(pics)-set(paths)),"reused",len(paths)-len(set(paths)))
print("alerts",len(Path("logs/alerts.txt").read_text(encoding="utf8").splitlines()),"auth lines",len(Path("logs/auth_audit.log").read_text(encoding="utf8").splitlines()))
old=json.loads(Path("evaluation/baseline/logs/baseline_results.json").read_text(encoding="utf8"))
print(old.keys())
print("archive",zipfile.ZipFile("legacy/video_source.zip").namelist())
for d in ("app","models","outputs","datasets/no_parking","datasets/trespassing"):
    print(d,Path(d).exists(),len([p for p in Path(d).rglob("*") if p.is_file()]))
