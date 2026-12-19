"""Settings. Values from the environment win over the defaults."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ROADSENTRY_DATA", ROOT / "data"))
MODELS = Path(__file__).parent / "models"
# Finds and follows vehicles: IISc's YOLO11-S, trained on Bengaluru traffic-camera
# footage (UVH-26). It knows autos, buses and two-wheelers seen from a pole.
# Set ROADSENTRY_VEHICLE_MODEL=none to find vehicles with MODEL alone.
VEHICLE_MODEL = os.getenv("ROADSENTRY_VEHICLE_MODEL", str(MODELS / "uvh26-yolo11s.pt"))
# Finds people on foot and tractors, which the vehicle model has no class for.
# YOLO-World with the names built in: see scripts/build_model.py.
# Set ROADSENTRY_MODEL=yolo11n.pt (and the vehicle model to none) for the small COCO model.
MODEL = os.getenv("ROADSENTRY_MODEL", str(MODELS / "roadsentry-world.pt"))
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
LABELS = {
    "passenger bus": "bus", "tuk tuk": "auto-rickshaw", "electric rickshaw": "auto-rickshaw",
    # UVH-26 classes. "Others" (odd and farm vehicles) is kept only when MODEL sees a tractor there.
    "hatchback": "car", "sedan": "car", "suv": "car", "muv": "car", "van": "car", "tempo-traveller": "car",
    "mini-bus": "bus", "lcv": "truck", "three-wheeler": "auto-rickshaw", "two-wheeler": "motorcycle",
}
