"""How often each model names Indian vehicles right, on 120 UVH-26 traffic-camera images.

UVH-26 (AIM@IISc, CC BY 4.0) has Bengaluru Safe City camera images with every vehicle
boxed by people. The 120 images in scripts/uvh26_images.txt each have two or more
auto-rickshaws. They are downloaded (about 390 MB) into data/uvh26 the first time.

A labelled vehicle is named right when a predicted box of the same type covers it with
an overlap (intersection over union) of 0.5 or more. Each predicted box is used once.

Run: python -m scripts.check_labels
"""

import json
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from roadsentry import config
from roadsentry.pipeline import label_of, overlap

SOURCE = "https://huggingface.co/datasets/iisc-aim/UVH-26/resolve/main/"
LABELS = "UVH-26-Val/UVH-26-MV-Val.json"
IMAGES = Path(__file__).with_name("uvh26_images.txt")
HERE = config.DATA_DIR / "uvh26"
# UVH-26 class numbers to our names. Vans, tempo travellers and "others" are left out.
TRUTH = {1: "car", 2: "car", 3: "car", 4: "car", 5: "bus", 10: "bus", 6: "truck", 9: "truck",
         7: "auto-rickshaw", 8: "motorcycle", 12: "bicycle"}
SHOWN = ["auto-rickshaw", "car", "truck", "bus", "motorcycle"]


def fetch(path: str) -> Path:
    target = HERE / Path(path).name
    if not target.exists():
        HERE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(SOURCE + path, target)
    return target


def score(model_path: str) -> dict[str, Counter]:
    from ultralytics import YOLO

    model = YOLO(model_path)
    names = {i: label_of(n) for i, n in model.names.items()}
    keep = [i for i, n in names.items() if n in config.VEHICLES]
    data = json.loads(fetch(LABELS).read_text())
    ids = {im["file_name"]: im["id"] for im in data["images"]}
    boxes = defaultdict(list)
    for a in data["annotations"]:
        if a["category_id"] in TRUTH:
            x, y, w, h = a["bbox"]
            boxes[a["image_id"]].append((TRUTH[a["category_id"]], (x, y, x + w, y + h)))
    result: dict[str, Counter] = defaultdict(Counter)
    for path in IMAGES.read_text().split():
        image = fetch(path)
        found = model.predict(image, imgsz=config.IMAGE_SIZE, conf=config.MIN_CONFIDENCE,
                              agnostic_nms=True, classes=keep, verbose=False)[0].boxes
        preds = [(names[int(c)], tuple(b)) for c, b in zip(found.cls.tolist(), found.xyxy.tolist())]
        used = set()
        for truth, box in boxes[ids[image.name]]:
            best, pick = 0.5, None
            for j, (_, p) in enumerate(preds):
                if j not in used and (o := overlap(box, p)) >= best:
                    best, pick = o, j
            if pick is None:
                result[truth]["missed"] += 1
            else:
                used.add(pick)
                result[truth][preds[pick][0]] += 1
    return result


if __name__ == "__main__":
    runs = {"YOLO-World alone": config.MODEL, "IISc UVH-26 YOLO11-S": config.VEHICLE_MODEL}
    scores = {name: score(path) for name, path in runs.items()}
    print("| Vehicles in the images | " + " | ".join(runs) + " |")
    print("|---|" + "---|" * len(runs))
    for kind in SHOWN:
        total = sum(next(iter(scores.values()))[kind].values())
        cells = [f"{s[kind][kind] / total:.0%}" for s in scores.values()]
        print(f"| {total} {kind} | " + " | ".join(cells) + " |")
