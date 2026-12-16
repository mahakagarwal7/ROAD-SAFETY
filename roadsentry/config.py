"""Settings. Values from the environment win over the defaults."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ROADSENTRY_DATA", ROOT / "data"))
# YOLO-World with Indian vehicle names built in. See scripts/build_model.py.
# Set ROADSENTRY_MODEL=yolo11n.pt to use the smaller and faster COCO model instead.
MODEL = os.getenv("ROADSENTRY_MODEL", str(Path(__file__).parent / "models" / "roadsentry-world.pt"))
IMAGE_SIZE = int(os.getenv("ROADSENTRY_IMGSZ", "960"))
TARGET_FPS = float(os.getenv("ROADSENTRY_TARGET_FPS", "15"))
MIN_CONFIDENCE = float(os.getenv("ROADSENTRY_CONF", "0.25"))
MAX_UPLOAD_MB = int(os.getenv("ROADSENTRY_MAX_UPLOAD_MB", "500"))

VEHICLES = ("car", "motorcycle", "bus", "truck", "bicycle", "auto-rickshaw", "tractor")
HEAVY = ("bus", "truck", "tractor")
TWO_WHEELERS = ("motorcycle", "bicycle")

# The words the model was given, and the name we show. "Tuk tuk" finds both petrol
# autos and battery e-rickshaws (totos) better than "auto rickshaw" does. Plain "bus"
# took white box trucks for buses; "passenger bus" does not.
PROMPTS = ["car", "motorcycle", "passenger bus", "truck", "bicycle", "person", "tuk tuk", "electric rickshaw", "tractor"]
LABELS = {"passenger bus": "bus", "tuk tuk": "auto-rickshaw", "electric rickshaw": "auto-rickshaw"}
