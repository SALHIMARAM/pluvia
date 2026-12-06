from helpers import MOUNT, reading, series
from quality import assess_series


def test_good_reading_is_trusted():
    q = assess_series([reading(0, 40)], MOUNT)[0]
    assert q.valid and q.confidence == 1.0 and q.issues == ()


def test_sensor_fault_flag_rejects():
    q = assess_series([reading(0, 40, flags=1)], MOUNT)[0]
    assert not q.valid and q.confidence <= 0.1
    assert "fault" in q.issues[0]


def test_distance_zero_is_inside_dead_zone():
    q = assess_series([reading(0, 40, distance=0)], MOUNT)[0]
    assert not q.valid


def test_distance_beyond_mounting_height_rejects():
    q = assess_series([reading(0, 40, distance=400)], MOUNT)[0]
    assert not q.valid


def test_low_battery_lowers_confidence_but_is_used():
    q = assess_series([reading(0, 40, battery=3.1)], MOUNT)[0]
    assert q.valid and q.confidence == 0.85


def test_odd_temperature_lowers_confidence():
    q = assess_series([reading(0, 40, temp=85)], MOUNT)[0]
    assert q.valid and q.confidence == 0.8


def test_single_spike_is_rejected_and_next_reading_is_fine():
    qs = assess_series(series([10, 12, 200, 14]), MOUNT)
    assert [q.valid for q in qs] == [True, True, False, True]


def test_real_step_change_is_accepted_once_confirmed():
    qs = assess_series(series([10, 100, 100]), MOUNT)
    assert [q.valid for q in qs] == [True, False, True]


def test_good_reading_after_a_faulty_one_is_not_a_jump():
    rs = series([20, 20, 22])
    rs[1] = reading(5, 20, flags=1, distance=0)  # garbage between two good readings
    qs = assess_series(rs, MOUNT)
    assert [q.valid for q in qs] == [True, False, True]


def test_first_reading_has_nothing_to_compare_with():
    assert assess_series([reading(0, 200)], MOUNT)[0].valid
