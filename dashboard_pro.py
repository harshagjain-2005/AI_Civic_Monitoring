"""Compatibility entry point for the Flask console and existing Python clients."""
import os
import sys


def configure():
    # Select the hash-checked local recording profile before constructing any workers.
    # Explicit deployment overrides remain available for controlled rollback.
    os.environ.setdefault("CIVICGUARD_GARBAGE_PROFILE", "academic_demo")
    os.environ.setdefault("CIVICGUARD_GARBAGE_MODE", "review")
    os.environ.setdefault("CIVICGUARD_GARBAGE_DEVICE", "auto")
    os.environ.setdefault("YOLO_OFFLINE", "true")
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")


if __name__ == "__main__":
    configure()

from backend import dashboard

if __name__ == "__main__":
    if dashboard.disposal.cfg["profile"] == "academic_demo":
        if dashboard.actor_profiles.waste_info(dashboard.garbage_model)["active"] != "academic_demo":
            raise SystemExit("Cannot verify the local YOLO26n garbage checkpoint. Check the loading messages.")
        if dashboard.coco_model is None or any(dashboard.coco_model.names.get(k) != label
                for k,label in dashboard.actor_profiles.LABELS.items()):
            raise SystemExit("Cannot verify the person and vehicle detector class map.")
        print("CivicGuard AI | YOLO26n garbage |", dashboard.actor_profiles.info(dashboard.coco_model)["label"],
              "| device", dashboard.disposal.cfg["device"])
    dashboard.main()
else:
    # Keep a single instance of mutable camera state even for legacy imports.
    sys.modules[__name__] = dashboard
