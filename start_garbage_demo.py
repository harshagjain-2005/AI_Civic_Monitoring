"""Compatibility alias for the unified CivicGuard launcher."""
from pathlib import Path
import runpy


def main():
    runpy.run_path(str(Path(__file__).with_name("dashboard_pro.py")),run_name="__main__")


if __name__ == "__main__":
    main()
