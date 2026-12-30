"""Resolve application defaults from the checkout, independent of the launch directory."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
CONFIG = ROOT / "config"
DETECTORS = ROOT / "models" / "detectors"
