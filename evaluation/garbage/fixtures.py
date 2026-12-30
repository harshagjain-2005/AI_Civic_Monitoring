"""Verify or explicitly fetch the small pinned local benchmark. No training or uploads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


MANIFEST = Path(__file__).with_name("trial_manifest.json")


def catalog():
    clips = json.loads(MANIFEST.read_text())["clips"]
    result, scenes, hashes = {}, {}, set()
    for c in clips:
        if not re.fullmatch(r"vid[0-9]{4}\.mp4", c["name"]) or c["name"] in result or c["sha256"] in hashes:
            raise ValueError("Invalid or duplicate clip")
        if scenes.setdefault(c["scene"], c["split"]) != c["split"]:
            raise ValueError("Cross-split scene")
        result[c["name"]] = c
        hashes.add(c["sha256"])
    return result


def verify_pair(root, clip, fetch=False):
    for name, uid, expected in (
            (clip["name"],clip["video_id"],clip["sha256"]),
            (clip["name"].replace(".mp4",".json"),clip["label_id"],clip["label_sha256"])):
        path = root/name
        if not path.exists() and fetch:
            import requests
            if not re.fullmatch(r"[\w-]{20,80}",uid):
                raise ValueError("Unexpected public file ID")
            root.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
                tmp = Path(stream.name)
            try:
                with requests.get("https://drive.usercontent.google.com/download",
                                  params={"id":uid,"export":"download"},stream=True,
                                  timeout=(10,60)) as response, tmp.open("wb") as out:
                    response.raise_for_status()
                    if not response.url.startswith("https://"):
                        raise ValueError("Expected HTTPS")
                    for block in response.iter_content(65536):
                        if out.tell()+len(block) > 15_000_000:
                            raise ValueError("Unexpected file size")
                        out.write(block)
                if hashlib.sha256(tmp.read_bytes()).hexdigest()!=expected:
                    raise ValueError(f"Download mismatch for {name}")
                os.link(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError(f"Hash mismatch for {name}")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--fetch",action="store_true")
    p.add_argument("--split",choices=["validation","holdout"],default="validation")
    args=p.parse_args()
    for clip in catalog().values():
        if clip["split"]==args.split:
            verify_pair(args.root,clip,args.fetch)
            print("Verified",clip["name"])
