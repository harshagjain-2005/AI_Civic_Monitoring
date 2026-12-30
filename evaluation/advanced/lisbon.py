"""Download only public CAVIAR movie/XML pairs. No code or archive extraction."""
from pathlib import Path
import hashlib
import json
from urllib.request import urlopen
import xml.etree.ElementTree as ET

OUT=Path("outputs/advanced/lisbon")
PAIRS={"OneLeaveShop1cor":"cols1gt","OneLeaveShop2cor":"cols2gt","OneStopMoveNoEnter1front":"fosmne1gt"}
SOURCE="https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA2/"


def download():
    OUT.mkdir(exist_ok=True,parents=True)
    records=[]
    for name,label in PAIRS.items():
        for filename in (name+".mpg",label+".xml"):
            path=OUT/filename
            url=SOURCE+name+"/"+filename
            if not path.exists():
                with urlopen(url,timeout=45) as f:
                    raw=f.read(25_000_000)
                    if len(raw)>=25_000_000 or len(raw)<1024 or not f.url.startswith(SOURCE):
                        raise ValueError("Check redirected URL or size")
                if filename.endswith(".xml"):
                    assert ET.fromstring(raw).tag=="dataset"
                else:
                    assert raw.startswith(b"\0\0\1")
                with path.open("xb") as f:
                    f.write(raw)
            records.append(dict(name=filename,url=url,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            print(filename,path.stat().st_size,flush=True)
    (OUT/"reserve.json").write_text(json.dumps(dict(files=records,license="CC BY-SA",
        credit="EC Funded CAVIAR project/IST 2001 37540, https://homepages.inf.ed.ac.uk/rbf/CAVIAR/"),indent=1))


if __name__=="__main__":
    download()
