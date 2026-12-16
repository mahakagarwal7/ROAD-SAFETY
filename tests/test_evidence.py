import csv
import io

import cv2
import numpy as np
import pytest
from reportlab.lib.styles import getSampleStyleSheet

from roadsentry import evidence
from roadsentry.evidence import NOTICE, MixedText, to_csv, to_pdf

SITE = dict(name="Khurda bypass", road="NH-16", km=12.5, width_m=7, length_m=30,
            calibration_error=0.05, limit_kmh=80, heavy_limit_kmh=60)
VIDEO = dict(filename="morning.mp4", sha256="ab" * 32)
JOB = dict(recorded_at="2026-12-17T09:30:00", unmeasured=3)
FLAG = dict(number=1, kind="over_speed", at="2026-12-17T09:30:12", video_s=12.0, label="car",
            track_id=7, speed_kmh=95.04, margin_kmh=4.8, peak_kmh=97.2, limit_kmh=80.0,
            detail="15 km/h above the 80 km/h limit")
BODY = getSampleStyleSheet()["BodyText"]


@pytest.fixture
def printed(monkeypatch):
    """Everything written on the sheet, in order."""
    seen = []
    plain, shaped = evidence.Paragraph, MixedText.__init__
    monkeypatch.setattr(evidence, "Paragraph", lambda t, s: (seen.append(t), plain(t, s))[1])
    monkeypatch.setattr(MixedText, "__init__", lambda self, t, s: (seen.append(t), shaped(self, t, s))[1])
    return seen


def rows(site, flags, video=VIDEO):
    return list(csv.DictReader(io.StringIO(to_csv(site, video, flags))))


def test_pdf_has_what_an_officer_needs(tmp_path, printed):
    cv2.imwrite(str(tmp_path / "violation_1.jpg"), np.full((270, 480, 3), 90, np.uint8))
    to_pdf(tmp_path / "e.pdf", SITE, VIDEO, JOB, [FLAG], tmp_path)
    pdf = (tmp_path / "e.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and b"/Subtype /Image" in pdf
    text = "\n".join(printed)
    for part in [NOTICE, "Khurda bypass, NH-16 km 12.5", "80 km/h (60 for bus and truck)",
                 VIDEO["sha256"], "5% assumed error", "3 moving vehicles",
                 "2026-12-17 09:30:12 (12.0 s into the video)",
                 "95 km/h, plus or minus 5 (peak 97)", FLAG["detail"], "violation_1.mp4",
                 "Accept / Reject", "Name and signature"]:
        assert part in text


def test_pdf_without_flags_or_photo(tmp_path, printed):
    to_pdf(tmp_path / "none.pdf", SITE, VIDEO, JOB, [], tmp_path)
    assert "No violations were found in this video." in printed
    to_pdf(tmp_path / "no_photo.pdf", SITE, VIDEO, JOB, [FLAG], tmp_path)
    assert b"/Subtype /Image" not in (tmp_path / "no_photo.pdf").read_bytes()


def test_names_with_special_characters_do_not_break_the_pdf(tmp_path):
    to_pdf(tmp_path / "e.pdf", {**SITE, "name": "A & B <b>chowk"}, VIDEO, JOB, [FLAG], tmp_path)


def test_csv_has_one_row_per_flag():
    row, = rows(SITE, [FLAG])
    assert (row["site"], row["kind"], row["speed_kmh"], row["limit_kmh"]) == (
        "Khurda bypass", "over_speed", "95.0", "80.0")
    assert row["video_sha256"] == VIDEO["sha256"] and row["notice"] == NOTICE
    assert rows({**SITE, "name": "खुर्दा"}, [FLAG])[0]["site"] == "खुर्दा"


@pytest.mark.parametrize("start", "=+-@")
def test_spreadsheet_does_not_run_a_name_as_a_formula(start):
    row, = rows({**SITE, "name": start + "1+1"}, [FLAG], {**VIDEO, "filename": start + "a.mp4"})
    assert row["site"] == f"'{start}1+1" and row["video_file"] == f"'{start}a.mp4"


@pytest.mark.parametrize("font, text", [("NotoDevanagari", "राष्ट्रीय"), ("NotoOriya", "ଖୋର୍ଦ୍ଧା")])
def test_hindi_and_odia_letters_are_joined(font, text):
    glyphs = [i.codepoint for i, _ in evidence._shape(font, text)]
    assert 0 not in glyphs  # 0 is the empty box
    assert len(glyphs) < len(text)


def test_hindi_and_odia_go_through_the_joining_step(tmp_path, monkeypatch):
    drawn, real = [], MixedText._draw_shaped
    monkeypatch.setattr(MixedText, "_draw_shaped",
                        lambda self, f, t, x, y: (drawn.append(t), real(self, f, t, x, y)))
    to_pdf(tmp_path / "e.pdf", {**SITE, "name": "खुर्दा chowk"}, {**VIDEO, "filename": "ଖୋର୍ଦ୍ଧା.mp4"},
           JOB, [FLAG], tmp_path)
    assert drawn == ["खुर्दा", "ଖୋର୍ଦ୍ଧା"]


def test_other_scripts_are_left_out_with_a_note():
    assert evidence._drawable("Salem சேலம்") == (
        "Salem (some letters cannot be printed, see evidence.csv)")


@pytest.mark.parametrize("name", ["राष्ट्रीयराजमार्ग" * 12 + ".mp4", "ଖୋର୍ଦ୍ଧା" * 20, "खु" + "a" * 200])
def test_long_name_stays_on_the_page(name):
    text = MixedText(name, BODY)
    width, height = text.wrap(386, 0)
    assert len(text.lines) > 1 and height > BODY.leading * len(text.lines)
    for line in text.lines:
        x, word = line[-1]
        assert x + sum(text._length(f, t) for f, t in word) <= 386
    words = [part for line in text.lines for _, word in line for part in word]
    assert "".join(t for _, t in words) == name
    # A break inside a joined letter would leave a dotted circle or a loose sign.
    shaped = [i.codepoint for f, t in words if f for i, _ in evidence._shape(f, t)]
    whole = [i.codepoint for w in text.words for f, t in w if f for i, _ in evidence._shape(f, t)]
    assert shaped == whole
