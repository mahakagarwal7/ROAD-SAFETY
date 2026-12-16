"""Four-point calibration: image pixels to metres on the road surface."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


class CalibrationError(ValueError):
    """The four points or the measured distances cannot be used."""


@dataclass
class Calibration:
    """A rectangle on the road, marked in the image and measured on the ground.

    Points are in this order: near-left, near-right, far-right, far-left.
    Road axes: x runs across the road, y runs along it, away from the camera.
    """

    points: list[list[float]]
    width_m: float
    length_m: float
    matrix: np.ndarray = field(init=False, repr=False)

    def __post_init__(self) -> None:
        quad = np.asarray(self.points, dtype=np.float32)
        if quad.shape != (4, 2) or not np.isfinite(quad).all():
            raise CalibrationError("Mark exactly four points.")
        if not (0 < self.width_m <= 100 and 0 < self.length_m <= 500):
            raise CalibrationError(
                "Width must be 0-100 m and length must be 0-500 m."
            )
        if not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
            raise CalibrationError(
                "The four lines cross or bend inwards. Mark the points in order: "
                "near-left, near-right, far-right, far-left."
            )
        if cv2.contourArea(quad) < 400:
            raise CalibrationError("The marked area is too small to measure speed.")
        if quad[:2, 1].mean() <= quad[2:, 1].mean():
            raise CalibrationError(
                "The near points must be lower in the picture than the far points."
            )
        if quad[0, 0] >= quad[1, 0] or quad[3, 0] >= quad[2, 0]:
            raise CalibrationError("The left points must be left of the right points.")
        road = np.array(
            [[0, 0], [self.width_m, 0], [self.width_m, self.length_m], [0, self.length_m]],
            dtype=np.float32,
        )
        self.matrix = cv2.getPerspectiveTransform(quad, road)

    def to_metres(self, pixels) -> np.ndarray:
        pts = np.asarray(pixels, dtype=np.float64).reshape(-1, 1, 2)
        if len(pts) == 0:
            return np.empty((0, 2))
        return cv2.perspectiveTransform(pts, self.matrix).reshape(-1, 2)

    def contains(self, metres, margin_m: float = 0.5) -> np.ndarray:
        """True for points inside the measured rectangle. Outside it we do not guess."""
        m = np.asarray(metres).reshape(-1, 2)
        return (
            (m[:, 0] >= -margin_m)
            & (m[:, 0] <= self.width_m + margin_m)
            & (m[:, 1] >= 0)
            & (m[:, 1] <= self.length_m)
        )

    def metres_per_pixel(self, pixel) -> float:
        """Road length covered by one vertical pixel at this place in the image."""
        x, y = pixel
        a, b = self.to_metres([[x, y - 0.5], [x, y + 0.5]])
        return float(np.linalg.norm(a - b))

    def top_down(self, frame: np.ndarray, height: int = 600) -> np.ndarray:
        """Bird's-eye picture of the marked area, for checking the calibration by eye."""
        scale = height / self.length_m
        width = int(np.clip(self.width_m * scale, 80, 900))
        to_picture = np.array(
            [[width / self.width_m, 0, 0], [0, -scale, height], [0, 0, 1]], dtype=np.float64
        )
        return cv2.warpPerspective(frame, to_picture @ self.matrix, (width, height))
