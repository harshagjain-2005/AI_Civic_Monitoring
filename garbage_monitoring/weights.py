"""Pinned, explicit downloads. Nothing is fetched during startup."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "models" / "garbage_monitoring"
MODELS = {
    "pose": ("Ultralytics/YOLO26", "070ac3c51435984d992ba92eb3f234daf4e4500d", "yolo26n-pose.pt",
             "eb3bb8268828aeaf515cec23a4bfafd793944a86fe9af94ba7823609c14522a9"),
    "taco": ("fabiocigaina/TACO-yolo11s", "6ee8e6fd4e4804b8d5885d09cbe373a8befcc728", "best_model.pt",
             "1b9c8379aca95efa75ec1f6ac803cabd3ba531b7d4b3f459101bcfd3aaae95ef")
}


def checkpoint(name, download=False):
    repo, rev, filename, expected = MODELS[name]
    path = ROOT / filename
    if download and not path.exists():
        import requests
        response = requests.get(f"https://huggingface.co/{repo}/resolve/{rev}/{filename}", timeout=(10, 90))
        response.raise_for_status()
        if sha256(response.content).hexdigest() != expected:
            raise ValueError(f"Hash mismatch for {repo}")
        ROOT.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(response.content)
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unexpected checkpoint at {path}")
    return path


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+", choices=MODELS)
    for key in parser.parse_args().models:
        print(checkpoint(key, download=True), MODELS[key][-1])
