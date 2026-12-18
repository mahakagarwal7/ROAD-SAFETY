"""Build roadsentry/models/roadsentry-world.pt, the model that finds people and tractors.

YOLO-World can look for any vehicle named in words. COCO-trained models such as
YOLO11n have no class for auto-rickshaws, totos or tractors: on Indian footage
they merged two e-rickshaws side by side into one "truck" box. The app now finds
other vehicles with IISc's UVH-26 YOLO11-S (see scripts/check_labels.py), and uses
this model for people on foot and tractors, and for everything when
ROADSENTRY_VEHICLE_MODEL=none.

The names are saved inside the model, so the app does not need CLIP to run it.
Building it does: Ultralytics downloads CLIP the first time (about 340 MB).

Run: python -m scripts.build_model
"""

from pathlib import Path

from ultralytics import YOLO

from roadsentry import config

if __name__ == "__main__":
    target = Path(config.MODEL)
    model = YOLO("yolov8s-worldv2.pt")
    model.set_classes(config.PROMPTS)
    target.parent.mkdir(parents=True, exist_ok=True)
    model.save(str(target))
    print(f"Saved {target} with: {', '.join(config.PROMPTS)}")
