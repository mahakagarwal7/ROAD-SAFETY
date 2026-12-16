"""CSV and PDF evidence sheets."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

import uharfbuzz as hb
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table

NOTICE = (
    "For review by an authorised officer. Speeds are camera estimates with the error shown. "
    "This is not a certified speed measurement and not a challan."
)
KIND = {"over_speed": "Over-speeding", "wrong_way": "Wrong way", "near_miss": "Near miss"}
COLUMNS = [
    "number", "kind", "at", "video_s", "label", "track_id", "speed_kmh", "margin_kmh",
    "peak_kmh", "limit_kmh", "detail",
]

FONTS = Path(__file__).parent / "fonts"
SCRIPTS = {"NotoDevanagari": ("NotoSansDevanagari.ttf", "\u0900-\u097f"),
           "NotoOriya": ("NotoSansOriya.ttf", "\u0b00-\u0b7f")}
RUNS = re.compile("|".join(f"[{r}]+" for _, r in SCRIPTS.values())
                  + "|[^" + "".join(r for _, r in SCRIPTS.values()) + "]+")
HB_FONTS = {n: hb.Font(hb.Face(hb.Blob.from_file_path(str(FONTS / f)))) for n, (f, _) in SCRIPTS.items()}


def _font(text: str) -> str | None:
    return next((n for n, (_, r) in SCRIPTS.items() if re.match(f"[{r}]", text)), None)


def _text(value: str, style) -> Flowable:
    """Text that prints correctly in English, Hindi and Odia."""
    if any(_font(c) for c in value):
        return MixedText(value, style)
    return Paragraph(escape(_drawable(value)), style)


def _drawable(value: str) -> str:
    """A row of black boxes helps nobody. Leave out what has no font here, and say so."""
    kept = "".join(
        c for c in value if _font(c) or c.encode("cp1252", "ignore")
    )
    return kept if kept == value else f"{kept.strip()} (some letters cannot be printed, see evidence.csv)"


class GlyphPen:
    """Copies a letter's outline from HarfBuzz into a ReportLab path."""

    def __init__(self, path, x: float, y: float, scale: float) -> None:
        self.path, self.x, self.y, self.scale, self.at = path, x, y, scale, (0.0, 0.0)

    def _page(self, *points):
        return [v for px, py in points for v in (self.x + px * self.scale, self.y + py * self.scale)]

    def moveTo(self, p):
        self.path.moveTo(*self._page(p))
        self.at = p

    def lineTo(self, p):
        self.path.lineTo(*self._page(p))
        self.at = p

    def curveTo(self, a, b, p):
        self.path.curveTo(*self._page(a, b, p))
        self.at = p

    def qCurveTo(self, c, p):
        (x0, y0), (cx, cy), (x1, y1) = self.at, c, p
        self.curveTo((x0 + 2 / 3 * (cx - x0), y0 + 2 / 3 * (cy - y0)),
                     (x1 + 2 / 3 * (cx - x1), y1 + 2 / 3 * (cy - y1)), p)

    def closePath(self):
        self.path.close()


def _shape(font: str, text: str):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(HB_FONTS[font], buffer)
    return list(zip(buffer.glyph_infos, buffer.glyph_positions))


class MixedText(Flowable):
    """Words in several scripts. ReportLab does not join Indian letters, so HarfBuzz does."""

    def __init__(self, value: str, style) -> None:
        super().__init__()
        self.style = style
        self.words = [
            [(_font(part), part) for part in RUNS.findall(word)] for word in _drawable(value).split()
        ]

    def _length(self, font, text) -> float:
        size = self.style.fontSize
        if not font:
            return pdfmetrics.stringWidth(text, self.style.fontName, size)
        scale = size / HB_FONTS[font].face.upem
        return sum(p.x_advance for _, p in _shape(font, text)) * scale

    def _fit(self, word, width):
        """Split a word that is wider than the line, never inside a joined letter."""
        if sum(self._length(f, t) for f, t in word) <= width:
            return [word]
        parts, x = [[]], 0.0
        for font, text in word:
            starts = sorted({i.cluster for i, _ in _shape(font, text)}) if font else range(len(text))
            for a, b in zip(starts, [*starts[1:], len(text)]):
                length = self._length(font, text[a:b])
                if x and x + length > width:
                    parts.append([])
                    x = 0.0
                if parts[-1] and parts[-1][-1][0] == font:
                    parts[-1][-1] = (font, parts[-1][-1][1] + text[a:b])
                else:
                    parts[-1].append((font, text[a:b]))
                x += length
        return parts

    def wrap(self, width, _height):
        space = self._length(None, " ")
        self.lines, x = [[]], 0.0
        for word in (part for word in self.words for part in self._fit(word, width)):
            length = sum(self._length(f, t) for f, t in word)
            if x and x + length > width:
                self.lines.append([])
                x = 0.0
            self.lines[-1].append((x, word))
            x += length + space
        self.width, self.height = width, len(self.lines) * self.style.leading * 1.15
        return self.width, self.height

    def draw(self):
        size, step = self.style.fontSize, self.style.leading * 1.15
        for n, line in enumerate(self.lines):
            y = self.height - n * step - size
            for x, word in line:
                for font, text in word:
                    if font:
                        self._draw_shaped(font, text, x, y)
                    else:
                        self.canv.setFont(self.style.fontName, size)
                        self.canv.drawString(x, y, text)
                    x += self._length(font, text)

    def _draw_shaped(self, font, text, x, y) -> None:
        scale = self.style.fontSize / HB_FONTS[font].face.upem
        path = self.canv.beginPath()
        for info, place in _shape(font, text):
            pen = GlyphPen(path, x + place.x_offset * scale, y + place.y_offset * scale, scale)
            HB_FONTS[font].draw_glyph_with_pen(info.codepoint, pen)
            x += place.x_advance * scale
        self.canv.drawPath(path, stroke=0, fill=1)


def _cell(value):
    """Stop spreadsheets from running text that starts like a formula."""
    if isinstance(value, float):
        return round(value, 1)
    if isinstance(value, str) and value[:1] in "=+-@\t\r":
        return "'" + value
    return value


def to_csv(site: dict, video: dict, violations: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["site", "road", "km", *COLUMNS, "video_file", "video_sha256", "notice"])
    for v in violations:
        writer.writerow(
            [
                _cell(x)
                for x in [
                    site["name"], site["road"], site["km"], *(v[c] for c in COLUMNS),
                    video["filename"], video["sha256"], NOTICE,
                ]
            ]
        )
    return out.getvalue()


def to_pdf(path: Path, site: dict, video: dict, job: dict, violations: list[dict], folder: Path):
    styles = getSampleStyleSheet()
    body, title, heading = styles["BodyText"], styles["Title"], styles["Heading3"]
    title.alignment = 0

    story = [
        Paragraph("Speed evidence sheet", title),
        Paragraph(f"<b>{NOTICE}</b>", body),
        Spacer(1, 4 * mm),
        _facts(
            [
                ("Place", f"{site['name']}, {site['road']} km {site['km']:g}"),
                ("Recording started", job["recorded_at"].replace("T", " ")),
                ("Speed limit", _limit(site)),
                ("Video file", video["filename"]),
                ("Video SHA-256", video["sha256"]),
                ("Calibration",
                 f"{site['width_m']:g} m x {site['length_m']:g} m marked on the road, "
                 f"{site['calibration_error'] * 100:g}% assumed error"),
                ("Flagged", str(len(violations))),
                ("Too brief to time", f"{job.get('unmeasured', 0)} moving vehicles"),
            ],
            body,
        ),
        Spacer(1, 6 * mm),
    ]
    if not violations:
        story.append(Paragraph("No violations were found in this video.", body))
    for v in violations:
        facts = [
            ("Time", f"{v['at'].replace('T', ' ')} ({v['video_s']:.1f} s into the video)"),
            ("Vehicle", f"{v['label']}, track {v['track_id']}"),
            ("Speed", f"{v['speed_kmh']:.0f} km/h, plus or minus {v['margin_kmh']:.0f} "
                      f"(peak {v['peak_kmh']:.0f})"),
            ("Limit", f"{v['limit_kmh']:.0f} km/h"),
            ("Reason", v["detail"]),
            ("Clip", f"violation_{v['number']}.mp4"),
            ("Officer decision", "Accept / Reject"),
            ("Name and signature", ""),
        ]
        block = [Paragraph(f"{v['number']}. {KIND[v['kind']]}", heading)]
        still = folder / f"violation_{v['number']}.jpg"
        if still.exists():
            block += [Image(str(still), width=110 * mm, height=62 * mm, kind="proportional"),
                      Spacer(1, 2 * mm)]
        table = _facts(facts, body)
        table.setStyle([("BOTTOMPADDING", (0, -1), (-1, -1), 8 * mm)])  # room to sign
        block += [table, Spacer(1, 6 * mm)]
        story.append(KeepTogether(block))

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(18 * mm, 10 * mm, "RoadSentry AI. Officer review required.")
        canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")

    SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=18 * mm, title="Speed evidence sheet",
    ).build(story, onFirstPage=footer, onLaterPages=footer)


def _limit(site: dict) -> str:
    heavy = site["heavy_limit_kmh"]
    return f"{site['limit_kmh']:.0f} km/h" + (f" ({heavy:.0f} for bus and truck)" if heavy else "")


def _facts(rows, style) -> Table:
    table = Table(
        [[Paragraph(k, style), _text(str(v), style)] for k, v in rows],
        colWidths=[38 * mm, 136 * mm],
    )
    table.setStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ])
    return table
