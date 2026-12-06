"""Every tunable number of the risk engine in one place.

Each value can be overridden in .env with the prefix RISK_ (example: RISK_CONFIRM_READINGS=1).
The values marked "hardware" are assumptions: confirm them with the hardware member.
"""
import os
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Params:
    # --- data quality ---
    min_distance_cm: float = 20.0    # hardware: below this the ultrasonic sensor is in its dead zone
    overshoot_cm: float = 30.0       # a distance beyond mounting height + this is not physical
    max_rate_cm_min: float = 12.0    # a level change faster than this between two readings is a glitch
    low_battery_v: float = 3.3       # hardware: below this the reading is slightly less trusted
    temp_min_c: float = -20.0        # outside this range the temperature probe is suspect
    temp_max_c: float = 60.0

    # --- history windows (minutes) ---
    history_min: float = 30.0        # how far back readings are loaded from the database
    rate_window_min: float = 15.0    # rate of rise is measured over this window
    rain_window_min: float = 30.0    # "rain recently" looks back this far

    # --- rules ---
    confirm_readings: int = 2        # readings that must agree before the level goes UP (1 = off)
    eta_warning_min: float = 30.0    # warning if the critical level is expected within this time
    rate_clear_factor: float = 0.5   # to go DOWN, the rise rate must be below this x rise_rate_watch
    rate_min_points: int = 3         # valid readings needed before the rise rate can raise the level

    # --- rain sensor (hardware) ---
    rain_analog_min: float = 0.3     # rain_analog / rain_analog_max at or above this means rain
    rain_analog_max: int = 1023      # ADC full scale; a higher value means wetter


def from_env(env=None) -> Params:
    env = os.environ if env is None else env
    values = {}
    for f in fields(Params):
        raw = env.get("RISK_" + f.name.upper())
        if raw is None or not raw.strip():
            continue
        try:
            values[f.name] = f.type(raw.strip())
        except ValueError:
            raise ValueError(f"RISK_{f.name.upper()} must be a {f.type.__name__}, got {raw!r}")
    return Params(**values)


DEFAULT = Params()
