import pytest

from helpers import TH
from params import Params
from rules import Thresholds, decide, level_by_height, level_by_rate

P = Params()


def run(prev, levels, rate=None, eta=None, rain=False, n_points=3, th=TH, p=P):
    return decide(prev, levels, rate, eta, rain, th, n_points, p)


def test_height_boundaries():
    assert level_by_height(74.9, TH) == "normal"
    assert level_by_height(75, TH) == "watch"
    assert level_by_height(112.5, TH) == "warning"
    assert level_by_height(149.9, TH) == "warning"
    assert level_by_height(150, TH) == "critical"


def test_one_reading_above_a_threshold_is_not_enough():
    assert run("normal", [10, 80]).level == "normal"
    assert "waiting for confirmation" in run("normal", [10, 80]).reason


def test_two_readings_above_the_threshold_confirm():
    assert run("normal", [80, 85]).level == "watch"
    assert run("watch", [120, 125]).level == "warning"
    assert run("warning", [155, 160]).level == "critical"


def test_confirmation_can_be_switched_off():
    assert run("normal", [10, 160], p=Params(confirm_readings=1)).level == "critical"


def test_rise_rate_with_rain_gives_watch():
    d = run("normal", [20, 30, 40], rate=2.5, eta=44, rain=True)
    assert d.level == "watch" and "early warning" in d.reason


def test_rise_rate_without_rain_and_low_level_gives_nothing():
    assert run("normal", [20, 30, 40], rate=2.5, eta=44, rain=False).level == "normal"


def test_critical_expected_soon_gives_warning_before_the_level_is_high():
    assert run("normal", [40, 52, 62], rate=4.0, eta=22, rain=True).level == "warning"


def test_rise_rate_never_gives_critical_by_itself():
    assert run("normal", [100, 108], rate=20.0, eta=2, rain=True).level == "warning"


def test_rise_rate_needs_enough_points():
    assert level_by_rate(5.0, 10, True, 60, TH, n_points=2) == "normal"
    assert level_by_rate(5.0, 10, True, 60, TH, n_points=3) == "warning"


def test_slow_rise_below_the_rate_threshold_is_ignored():
    assert run("normal", [20, 25], rate=1.0, eta=100, rain=True).level == "normal"


def test_rain_alone_never_raises_the_level():
    assert run("normal", [5, 5], rate=None, rain=True).level == "normal"


def test_hysteresis_keeps_the_level_until_clearly_below():
    assert run("critical", [160, 148]).level == "critical"          # 148 is not 3 cm below 150
    assert "keeping critical" in run("critical", [160, 148]).reason
    assert run("critical", [148, 146], rate=-1.0).level == "warning"  # 146 < 147


def test_going_down_is_blocked_while_the_water_still_rises():
    assert run("warning", [100, 100], rate=1.5).level == "warning"    # 1.5 >= 0.5 x 2.0
    assert run("warning", [100, 100], rate=0.5).level == "watch"


def test_big_drop_goes_down_step_by_step_in_one_evaluation():
    assert run("critical", [20, 20], rate=-3.0).level == "normal"


def test_no_flapping_around_a_threshold():
    level, history, changes = "normal", [], 0
    for h in [76, 76, 74, 76, 74, 76, 74, 76, 74]:   # hovering around the watch threshold (75)
        history.append(h)
        new = run(level, history).level
        changes += new != level
        level = new
    assert level == "watch" and changes == 1


def test_thresholds_are_read_from_the_site():
    th = Thresholds(watch_cm=10, warning_cm=20, critical_cm=30)
    assert run("normal", [25, 26], th=th).level == "warning"
