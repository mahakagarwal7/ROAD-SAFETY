# RoadSentry AI

Turns video from a fixed roadside camera into speed evidence for an officer, and into a ranked list of where and when to send speed vans.

![Home page: a clay Indian highway with a roadside camera timing each vehicle](docs/screens/1-home.png)

More screens: [measuring](docs/screens/5-measuring.png), [results](docs/screens/6-results.png), [where to send vans](docs/screens/7-send-vans.png), [did the van work](docs/screens/8-did-the-van-work.png), [phone](docs/screens/9-phone-home.png).

## 1. Theme and problem

**Theme 1: Safer Speeds on Rural Roads and Highways.**

In 2024, rural areas had 70.8% of India's road deaths, and over-speeding was linked to about 70% of crashes ([CoERS, IIT Madras](https://coers.iitm.ac.in/road-safety-hackathon-2027/)). Police have few speed vans and little data on where and when they would help most. Many roads already have a CCTV or toll camera, but nobody measures speed from it.

**Who it protects:** people on and beside rural highways, mainly two-wheeler riders and pedestrians, who are hurt most when others drive fast.

## 2. Solution overview

| Who | What they get |
|---|---|
| Police officer | Upload a video, get flagged vehicles with a clip, a picture, the speed and its error |
| SP or Collector | One printable page each week: which 5 km, which day, which two hours |
| SP or Collector, a week later | Whether speeding dropped on the stretch where the van went, compared with the rest of the road |
| NHAI or transport department | 85th-percentile speed against the limit, for each road segment |

An officer reviews every flag. RoadSentry does not issue challans and does not read number plates.

## 3. How it works

```
video -> find vehicles -> follow each one -> pixels to metres -> speed -> rules -> evidence sheet
  (IISc YOLO11-S +        (ByteTrack)        (4 marked points)                  -> district ranking
   YOLO-World)
```

- **Finding vehicles.** Two models look at every frame. A YOLO11-S that IISc trained on Bengaluru traffic-camera footage ([UVH-26](https://huggingface.co/iisc-aim/UVH-26)) finds cars, autos, two-wheelers, buses, trucks and bicycles. YOLO-World finds people on foot and tractors, which that model has no class for. A tractor box on top of a vehicle renames it, so nothing is counted twice.

- **Calibration.** You mark a measured rectangle on the road, once for each camera. A perspective transform turns pixels into metres. The page shows the road from above, so you can check that lane lines are straight and evenly spaced.
- **Speed.** A straight-line fit over each one-second window, then the median. It uses the video's own frame times, because phones change their frame rate.
- **Error.** Each speed has a plus-or-minus value that joins calibration error (5% by default) and measurement scatter. A vehicle is flagged for over-speeding only if its lowest likely speed is above the limit.
- **Not measured.** Vehicles outside the rectangle, cut off by the picture edge, with their wheels hidden behind another vehicle, or seen too briefly. The results page says how many were too brief.
- **Tracking mistakes.** If a track jumps from one vehicle to another, it is cut at the jump and only the longest part is timed.
- **Rules.** Over-speeding (with a separate bus and truck limit), wrong way, and passing within 1.5 m of a person on foot at 20 km/h or more.
- **Ranking.** Each vehicle over the limit adds (speed ÷ limit)⁴ − 1, after Nilsson's power model of fatal crashes. A slot needs 30 vehicles before it is ranked. Measuring the same file again at the same place replaces the earlier result. Rates are the average for one camera place.
- **Before and after.** Log when a van started on a 5 km stretch. The page compares the share of vehicles over the limit before and after, only at hours of the day filmed in both periods, and takes away the change on the rest of the same road. It says "dropped" only when the difference is unlikely to be chance (p < 0.05) and needs 30 vehicles on each side. It shows whether the place got safer, not why.

| Part | File |
|---|---|
| Calibration | `roadsentry/calibration.py` |
| Speed and error | `roadsentry/speed.py` |
| Violation rules | `roadsentry/rules.py` |
| Video processing | `roadsentry/pipeline.py` |
| District ranking | `roadsentry/intelligence.py` |
| Evidence sheet | `roadsentry/evidence.py` |
| Web app | `roadsentry/app.py`, `roadsentry/static/` (`app.js` routes between pages, `js/` holds one file per page) |
| 3D scenes | `roadsentry/static/js/scene/` (home page highway, 3D road on the vans page) |

## 4. Setup and run

You need Python 3.12 to 3.14. No graphics card, API key or database is needed. The vehicle finder (25 MB) comes with the repository.

```bash
git clone https://github.com/mahakagarwal7/ROAD-SAFETY.git
cd ROAD-SAFETY
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m roadsentry.app
```

Open http://127.0.0.1:8000 and:

1. Press **Try the sample clip**, then **Measure speeds**. Measuring takes about 35 seconds on a 16-thread laptop. The sample has no known recording time, so the app fills in a made-up one.
2. Choose a flagged vehicle to see its clip, then download the evidence sheet.
3. Open **Send vans** and choose **Show a simulated district**. Scroll down to **Did the van work?** for the before and after comparison.

The home page tells the story on a 3D road. It needs WebGL 2; without it the page shows the text only. With reduced motion turned on in the system settings, nothing moves.

With Docker:

```bash
docker build -t roadsentry .
docker run --rm -p 127.0.0.1:8000:8000 -v roadsentry-data:/data roadsentry
```

Run the tests:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Running two models makes measuring about 1.5 times slower. To use YOLO-World alone, start the app with `ROADSENTRY_VEHICLE_MODEL=none`. For the smallest model, also set `ROADSENTRY_MODEL=yolo11n.pt`: it downloads 5 MB on first use and has no auto-rickshaw or tractor class.

There is no sign-in yet, so keep the app on your own computer or a private network. Videos and results stay in the `data` folder. You can delete a result from its page; delete an uploaded video from `data/videos`.

## 5. Data and components

| Item | Use | Licence |
|---|---|---|
| [UVH-26 YOLO11-S](https://huggingface.co/iisc-aim/UVH-26) by AIM@IISc (`roadsentry/models/uvh26-yolo11s.pt`, unchanged) | Finds vehicles, including auto-rickshaws | Apache-2.0 (Ultralytics YOLO itself is AGPL-3.0) |
| [UVH-26 dataset](https://huggingface.co/datasets/iisc-aim/UVH-26) (Sharma et al., [arXiv 2511.02563](https://arxiv.org/abs/2511.02563)) | 120 validation images used by `scripts/check_labels.py` to choose the model. Downloaded when asked, not stored here | CC BY 4.0 |
| [Ultralytics YOLO-World](https://docs.ultralytics.com/models/yolo-world/) (`yolov8s-worldv2`) | Finds people on foot and tractors | AGPL-3.0 |
| [CLIP](https://github.com/openai/CLIP) | Only for `scripts/build_model.py`, which writes the vehicle names into the model. Not needed to run the app | MIT |
| [ByteTrack](https://github.com/ifzhang/ByteTrack), through Ultralytics | Follows each vehicle | MIT |
| [OpenCV](https://opencv.org), [PyTorch](https://pytorch.org), [FastAPI](https://fastapi.tiangolo.com), [ReportLab](https://www.reportlab.com), [uharfbuzz](https://github.com/harfbuzz/uharfbuzz) | Video, model, web, PDF, Indian scripts | Apache-2.0, BSD-3, MIT, BSD, Apache-2.0 |
| [FFmpeg](https://ffmpeg.org), through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Writes the clips | GPL, BSD-2 |
| [Leaflet](https://leafletjs.com) and [OpenStreetMap](https://www.openstreetmap.org/copyright) | Map | BSD-2, ODbL |
| [three.js](https://threejs.org) 0.187 | 3D road on the home and vans pages | MIT |
| [GSAP](https://gsap.com) 3.15 with ScrollTrigger | Page and scroll animation | [GSAP standard no-charge licence](https://gsap.com/standard-license) |
| [Overpass](https://github.com/RedHatOfficial/Overpass) | Typeface | OFL-1.1 |
| [Noto Sans Devanagari and Oriya](https://github.com/notofonts) | Hindi and Odia on the evidence sheet | OFL-1.1 |
| [`vehicles.mp4` from Roboflow](https://supervision.roboflow.com/assets/) | Sample clip, downloaded when asked and not stored here | No licence stated that we could find |

The **simulated district is invented**. It is made by `roadsentry/simulate.py`, is marked on the district page and the printed page, and is ranked apart from measured roads.

This repository is under AGPL-3.0, because it uses Ultralytics YOLO.

## 6. Results

### Measured so far

**There is no field accuracy figure yet.** It needs test drives at known speeds. See [the field guide](docs/field-guide.md).

| Check | Result |
|---|---|
| Calculated tracks at 20 to 120 km/h with 0.3 m of position noise | Average error under 1 km/h, worst under 4 km/h |
| Sample clip: lane marks not used in the calibration | Within 1.6 m of their expected place, over 108 m and 144 m |
| Sample clip: two trucks | 92 and 93 km/h, believable for trucks limited to about 90 km/h |

**Naming Indian vehicles.** 120 Bengaluru traffic-camera images from the UVH-26 validation set, with each vehicle boxed by people. A vehicle counts as named right when a box of the right type covers it (overlap 0.5 or more). Run `python -m scripts.check_labels` to repeat it.

| Vehicles in the images | YOLO-World alone (before) | With the IISc model (now) |
|---|---|---|
| 442 auto-rickshaws | 20% | 85% |
| 372 cars | 78% | 89% |
| 144 trucks | 55% | 77% |
| 61 buses | 10% | 64% |
| 867 two-wheelers | 32% | 86% |

The IISc model was trained on other images from the same cameras, so these numbers favour it. On public videos of Mumbai roads seen from above, it named most black-and-yellow autos right, where YOLO-World alone called them cars. On a rural road video it found 7 e-rickshaws where YOLO-World found 6, but called 2 others trucks. On the sample clip both give the same flags, with speeds within 3 km/h.

The sample clip has no true speeds. Its scale comes from the usual motorway lane-mark spacing (6 m line, 12 m gap), which we assumed and did not measure. Use it to see the product work, not as proof of accuracy.

<!-- Paste the table from `python -m scripts.evaluate drives.csv` here. -->

### Where it fails

- **Moving cameras.** Dashcams and drones do not work. The calibration needs a still camera.
- **Moved or zoomed camera.** The calibration is then wrong and must be done again. The app does not detect this.
- **Distance.** Far vehicles cover few pixels. On the sample clip, one-second speeds differ from a car's own median by up to 10% over 144 m. Some of that may be real braking; we cannot tell them apart.
- **Short rectangles.** A fast vehicle can cross before it is timed. The app shows the highest speed it can time, and refuses a rectangle that cannot time 1.5 times the limit.
- **Swapped tracks.** A swap between two vehicles less than about 2 m apart can go unnoticed and give a wrong speed. Check the clip before you act on a flag.
- **Hills and curves.** The method assumes flat, straight road inside the rectangle.
- **Wrong vehicle type.** About 1 in 7 autos is still missed or misnamed, some e-rickshaws and goods carts are called trucks, and far tractors are missed. A vehicle called a truck gets the bus and truck limit. When only that lower limit makes it a violation, the evidence says so and asks the officer to check the vehicle type.
- **Night and rain.** Not tested yet. We expect more missed vehicles.
- **Heavy traffic.** Vehicles that hide each other's wheels are skipped, so counts are low.
- **Wrong way on two-way roads.** Works only when the rectangle covers a single direction.
- **Wrong way and near miss.** Tested on calculated tracks only, not on real footage.
- **Short recordings.** On a busy road, 30 vehicles can pass in a minute or two, and the slot is then ranked. Film at least 15 to 30 minutes at each place before you trust the ranking.
- **85th percentile.** It includes slow, congested traffic and all vehicle types together.
- **Evidence sheet.** Prints English, Hindi and Odia. Other scripts are left out with a note.

### Legal limit

Speeds are estimates for planning and officer review. Challans need a certified device.

## 7. Demo and pitch links

- Demo video: [watch on Google Drive](https://drive.google.com/file/d/1-DwFBhUgiB4bDsz5rXUiX_zDpnxqV2_C/view?usp=sharing) (1 min 55 s, the real app working on the sample clip, [script](docs/demo-video-script.md))
- Pitch deck: [docs/RoadSentry_AI_Deck.pdf](docs/RoadSentry_AI_Deck.pdf) (10 slides)

## 8. Team

| Name | Role | Built |
|---|---|---|
| Mahak Agarwal | Computer vision and back end | Road calibration, speed measurement and error, vehicle tracking, rules, PDF and CSV evidence sheets, the server, the first web page, district ranking, accuracy check, Docker |
| Abhinav Singh | Detection and front end | Indian vehicle detection (autos, e-rickshaws, tractors), the before/after van check, the 3D web app redesign |
