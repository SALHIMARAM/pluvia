"""Features: turn a time series of readings into the numbers the model sees.

The SAME code is used for training and for live predictions. If the two ever
differ, the model silently gives wrong answers (this is called training/serving skew).
"""
import numpy as np
import pandas as pd

STEP_MIN = 5        # one row = 5 minutes
HORIZON_STEPS = 6   # we predict 30 minutes ahead (6 x 5 min)
WARMUP_STEPS = 12   # 60 minutes of history are needed for the longest rain window

FEATURES = [
    "level_frac",     # water level / critical level (0 = empty, 1 = critical)
    "remaining_cm",   # centimetres left before the critical level
    "rate5",          # rise speed over the last 5 minutes (cm/min)
    "rate10",         # rise speed over the last 10 minutes (cm/min)
    "accel",          # is the rise speeding up? (cm/min per step)
    "rain_now",       # wetness now (0..1)
    "rain_sum_15",    # wetness added up over 15 minutes
    "rain_sum_30",
    "rain_sum_60",
    "rain_duty_30",   # share of the last 30 minutes where the digital rain sensor was ON
    "eta_min",        # physical estimate: minutes to overflow at the current speed
    "vulnerability",  # fixed property of the site (0..1)
]


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """df needs: series_id, level, rain_wet, rain_digital, h_crit, vulnerability.
    Rows must be sorted by time inside each series_id, one row per 5 minutes.
    Missing values (NaN) are allowed: XGBoost handles them natively."""
    g = df.groupby("series_id", sort=False)
    lvl = df["level"]
    lag1 = g["level"].shift(1)
    lag2 = g["level"].shift(2)

    out = pd.DataFrame(index=df.index)
    out["level_frac"] = lvl / df["h_crit"]
    out["remaining_cm"] = df["h_crit"] - lvl
    out["rate5"] = (lvl - lag1) / STEP_MIN
    out["rate10"] = (lvl - lag2) / (2 * STEP_MIN)
    out["accel"] = out["rate5"] - (lag1 - lag2) / STEP_MIN
    out["rain_now"] = df["rain_wet"]
    for steps, name in ((3, "rain_sum_15"), (6, "rain_sum_30"), (12, "rain_sum_60")):
        out[name] = g["rain_wet"].transform(lambda s, n=steps: s.rolling(n, min_periods=1).sum())
    out["rain_duty_30"] = g["rain_digital"].transform(lambda s: s.rolling(6, min_periods=1).mean())

    rising = out["rate5"] > 1e-6
    eta = np.where(rising, out["remaining_cm"] / out["rate5"].where(rising, 1.0), 999.0)
    eta = np.clip(eta, 0, 999)
    out["eta_min"] = np.where(out["rate5"].isna() | out["remaining_cm"].isna(), np.nan, eta)
    out["vulnerability"] = df["vulnerability"]
    return out[FEATURES]