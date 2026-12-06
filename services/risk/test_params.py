import pytest

from params import DEFAULT, Params, from_env


def test_defaults_when_nothing_is_set():
    assert from_env({}) == DEFAULT


def test_values_can_be_overridden_from_the_environment():
    p = from_env({"RISK_CONFIRM_READINGS": "1", "RISK_MAX_RATE_CM_MIN": "20.5", "RISK_RAIN_ANALOG_MAX": "4095"})
    assert p.confirm_readings == 1 and isinstance(p.confirm_readings, int)
    assert p.max_rate_cm_min == 20.5
    assert p.rain_analog_max == 4095
    assert p.eta_warning_min == Params().eta_warning_min  # untouched


def test_blank_values_are_ignored():
    assert from_env({"RISK_CONFIRM_READINGS": "  "}) == DEFAULT


def test_a_bad_value_gives_a_clear_error():
    with pytest.raises(ValueError, match="RISK_CONFIRM_READINGS"):
        from_env({"RISK_CONFIRM_READINGS": "two"})
