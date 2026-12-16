"""Settings. Values from the environment win over the defaults."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ROADSENTRY_DATA", ROOT / "data"))
MODEL = os.getenv("ROADSENTRY_MODEL", str(DATA_DIR / "models" / "yolo11n.pt"))
IMAGE_SIZE = int(os.getenv("ROADSENTRY_IMGSZ", "960"))
TARGET_FPS = float(os.getenv("ROADSENTRY_TARGET_FPS", "15"))
MIN_CONFIDENCE = float(os.getenv("ROADSENTRY_CONF", "0.25"))
MAX_UPLOAD_MB = int(os.getenv("ROADSENTRY_MAX_UPLOAD_MB", "500"))

VEHICLES = ("car", "motorcycle", "bus", "truck", "bicycle")
HEAVY = ("bus", "truck")
TWO_WHEELERS = ("motorcycle", "bicycle")
