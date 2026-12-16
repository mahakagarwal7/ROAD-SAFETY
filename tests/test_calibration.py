import cv2
import numpy as np
import pytest

from roadsentry.calibration import Calibration, CalibrationError

QUAD = [[200, 700], [1080, 700], [740, 300], [540, 300]]


def calibration():
    return Calibration(QUAD, width_m=10.5, length_m=60)


def test_corners_map_to_the_measured_rectangle():
    got = calibration().to_metres(QUAD)
    assert np.allclose(got, [[0, 0], [10.5, 0], [10.5, 60], [0, 60]], atol=1e-3)


def test_road_points_survive_the_trip_to_pixels_and_back():
    cal = calibration()
    road = np.array([[5.0, 5.0], [5.0, 30.0], [5.0, 55.0]])
    pixels = cv2.perspectiveTransform(road.reshape(-1, 1, 2), np.linalg.inv(cal.matrix))
    assert np.allclose(cal.to_metres(pixels.reshape(-1, 2)), road, atol=1e-3)


def test_one_pixel_covers_more_road_far_away():
    cal = calibration()
    assert cal.metres_per_pixel([640, 320]) > 2 * cal.metres_per_pixel([640, 680])


@pytest.mark.parametrize("points", [
    [QUAD[0], QUAD[2], QUAD[1], QUAD[3]],
    [QUAD[3], QUAD[2], QUAD[1], QUAD[0]],
    [QUAD[1], QUAD[0], QUAD[3], QUAD[2]],
    QUAD[:3],
    [[0, 5], [5, 5], [5, 0], [0, 0]],
])
def test_bad_points_are_refused(points):
    with pytest.raises(CalibrationError):
        Calibration(points, 10, 50)


@pytest.mark.parametrize("width, length", [(0, 50), (10, -1), (10, 5000), (float("nan"), 50)])
def test_bad_distances_are_refused(width, length):
    with pytest.raises(CalibrationError):
        Calibration(QUAD, width, length)


def test_points_outside_the_rectangle_are_not_measured():
    inside = calibration().contains([[5, 30], [5, 61], [5, -1], [12, 30]])
    assert inside.tolist() == [True, False, False, False]


def test_view_from_above_shows_near_road_at_the_bottom():
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[600:] = 255
    picture = calibration().top_down(frame)
    assert picture.shape[0] == 600
    assert picture[-1].mean() > 200 and picture[0].mean() < 50
