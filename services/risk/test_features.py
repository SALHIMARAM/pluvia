import pytest

from features import (is_raining, rain_intensity, rate_of_rise, rained_recently, recent_points,
                      time_to_critical)
from helpers import T0, reading
from datetime import timedelta


def pts(levels, step=5):
    return [(T0 + timedelta(minutes=i * step), lv) for i, lv in enumerate(levels)]


def test_rate_of_a_steady_rise():
    assert rate_of_rise(pts([0, 10, 20, 30])) == pytest.approx(2.0)


def test_rate_of_a_fall_is_negative():
    assert rate_of_rise(pts([40, 30, 20])) == pytest.approx(-2.0)


def test_rate_ignores_one_wrong_point():
    assert rate_of_rise(pts([0, 10, 100, 30])) == pytest.approx(2.0)


def test_rate_needs_two_points():
    assert rate_of_rise(pts([10])) is None
    assert rate_of_rise([]) is None


def test_rate_only_uses_the_recent_window():
    old_then_flat = pts([0, 50, 100, 100, 100, 100, 100])  # the rise is older than 15 minutes
    assert rate_of_rise(old_then_flat) == pytest.approx(0.0)
    assert len(recent_points(old_then_flat, 15)) == 4


def test_time_to_critical():
    assert time_to_critical(100, 5, 150) == pytest.approx(10.0)
    assert time_to_critical(100, 0, 150) is None
    assert time_to_critical(100, -2, 150) is None
    assert time_to_critical(100, None, 150) is None
    assert time_to_critical(155, 1, 150) == 0.0


def test_rain_detection():
    assert is_raining({"rain_digital": True, "rain_analog": 0})
    assert is_raining({"rain_digital": False, "rain_analog": 600})
    assert not is_raining({"rain_digital": False, "rain_analog": 100})
    assert not is_raining({"rain_digital": None, "rain_analog": None})


def test_rain_intensity_is_clamped():
    assert rain_intensity(None) is None
    assert rain_intensity(2000) == 1.0
    assert rain_intensity(-5) == 0.0
    assert rain_intensity(511.5) == pytest.approx(0.5)


def test_rained_recently_uses_a_window():
    rs = [reading(0, 10, rain=True)] + [reading(m, 10) for m in (10, 20, 30, 40)]
    assert not rained_recently(rs)               # the only rain is 40 minutes before the newest reading
    assert rained_recently(rs[:4])               # 30 minutes: still inside the window
