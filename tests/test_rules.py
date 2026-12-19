import numpy as np
import pytest

from roadsentry.rules import (
    NEAR_MISS, OVERSPEED, WRONG_WAY, Track, find_violations, is_rider_or_occupant,
)
from roadsentry.speed import measure


def track(kmh, label="car", id=1, x=5.0, start=5.0, seconds=3.0):
    """A vehicle or person moving away from the camera at a steady speed."""
    t = np.arange(0, seconds, 1 / 15)
    m = np.column_stack([np.full_like(t, x), start + kmh / 3.6 * t])
    return Track(id, label, list(t), list(m), measure(t, m))


def standing(x, y=20.0):
    return track(0, "person", id=9, x=x, start=y)


def kinds(*args, **kw):
    return [v.kind for v in find_violations(*args, **kw)]


@pytest.mark.parametrize("kmh, flagged", [(79, False), (82, False), (84, False), (85, True), (95, True)])
def test_overspeed_needs_more_than_the_error(kmh, flagged):
    assert kinds([track(kmh)], limit=80) == ([OVERSPEED] if flagged else [])


def test_flag_explains_itself():
    flag, = find_violations([track(95)], limit=80)
    assert flag.detail == "15 km/h above the 80 km/h limit"
    assert (flag.track_id, flag.label, flag.limit_kmh) == (1, "car", 80)


def test_buses_and_trucks_can_have_a_lower_limit():
    assert kinds([track(75, "truck")], limit=80, heavy_limit=60) == [OVERSPEED]
    assert kinds([track(75, "bus")], limit=80, heavy_limit=60) == [OVERSPEED]
    assert kinds([track(75, "car")], limit=80, heavy_limit=60) == []
    assert kinds([track(75, "truck")], limit=80) == []


def test_a_flag_only_under_the_heavy_limit_asks_to_check_the_vehicle():
    flag, = find_violations([track(75, "truck")], limit=80, heavy_limit=60)
    assert flag.detail == "15 km/h above the 60 km/h limit. Within the 80 km/h car limit: check it is a truck"
    flag, = find_violations([track(95, "truck")], limit=80, heavy_limit=60)
    assert flag.detail == "35 km/h above the 60 km/h limit"


def test_tractors_get_the_heavy_limit_and_autos_the_normal_one():
    assert kinds([track(50, "tractor")], limit=80, heavy_limit=40) == [OVERSPEED]
    assert kinds([track(50, "auto-rickshaw")], limit=80, heavy_limit=40) == []


def test_wrong_way():
    assert kinds([track(40)], limit=80, direction="towards") == [WRONG_WAY]
    assert kinds([track(40)], limit=80, direction="away") == []
    assert kinds([track(40)], limit=80, direction="both") == []


def test_slow_or_short_movement_is_not_wrong_way():
    assert kinds([track(9, seconds=5)], limit=80, direction="towards") == []  # 12 m, but slow
    assert kinds([track(25, seconds=1)], limit=80, direction="towards") == []  # faster, but 6.5 m


@pytest.mark.parametrize("gap, flagged", [(0.6, True), (1.4, True), (1.6, False), (3.6, False)])
def test_near_miss_gap_is_from_the_side_of_the_car(gap, flagged):
    person = standing(5 + 0.9 + gap)  # a car is about 1.8 m wide
    assert kinds([track(40), person], limit=80) == ([NEAR_MISS] if flagged else [])


def test_slow_vehicle_is_not_a_near_miss():
    assert kinds([track(12), standing(6.5, y=8)], limit=80) == []


def test_one_close_reading_is_not_enough():
    car, person = track(40), standing(30)
    person.metres[20] = car.metres[20] + [1.0, 0]
    assert kinds([car, person], limit=80) == []
    person.metres[21] = car.metres[21] + [1.0, 0]
    assert kinds([car, person], limit=80) == [NEAR_MISS]


def test_riders_are_not_pedestrians():
    car = track(40)
    assert kinds([car, track(38, "person", id=2, x=6.5)], limit=80) == []
    too_brief = Track(3, "person", car.times[:4], [m + [1.5, 0] for m in car.metres[:4]], None)
    assert kinds([car, too_brief], limit=80) == []


def test_person_on_a_bike_or_in_a_bus_is_not_on_foot():
    bike = (100, 100, 160, 220)
    assert is_rider_or_occupant((105, 60, 155, 190), bike, "motorcycle")
    assert not is_rider_or_occupant((300, 60, 340, 220), bike, "motorcycle")
    bus = (0, 0, 400, 300)
    assert is_rider_or_occupant((100, 50, 140, 150), bus, "bus")
    assert not is_rider_or_occupant((100, 150, 160, 298), bus, "bus")


def test_vehicle_without_a_speed_is_never_flagged():
    assert kinds([Track(1, "car", [0.0], [[5, 5]], None)], limit=10, direction="towards") == []


def test_flags_are_in_time_order():
    late = track(95, id=1)
    late.speed.times = late.speed.times + 10
    assert [v.track_id for v in find_violations([late, track(95, id=2)], limit=80)] == [2, 1]
