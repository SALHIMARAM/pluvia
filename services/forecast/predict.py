"""Live prediction: the probability that ONE site reaches its critical level within 30 minutes."""
import json
import logging
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

if __package__:
    from .features import FEATURES, STEP_MIN, WARMUP_STEPS, build_features
else:
    from features import FEATURES, STEP_MIN, WARMUP_STEPS, build_features

log = logging.getLogger("forecast")

RAIN_ADC_MAX = 1023.0   # ASSUMPTION: 10-bit analog input. Check the real calibration with the hardware team.
MIN_POINTS = 3          # fewer known levels than this: no prediction


def to_grid(readings):
    """Resample irregular readings onto a clean 5-minute grid ending at the newest reading.

    readings: list of dicts with time (datetime or ISO text), water_level_cm, rain_analog, rain_digital.
    For every grid point we take the most recent reading no older than 7.5 minutes; otherwise NaN.
    """
    df = pd.DataFrame(readings)
    df["time"] = pd.to_datetime(df["time"], utc=True).astype("datetime64[ns, UTC]")
    df = df.sort_values("time").drop_duplicates("time", keep="last")
    end = df["time"].iloc[-1]
    times = [end - timedelta(minutes=STEP_MIN * k) for k in range(WARMUP_STEPS, -1, -1)]
    grid = pd.DataFrame({"time": pd.Series(times).astype("datetime64[ns, UTC]")})
    merged = pd.merge_asof(grid, df, on="time", direction="backward",
                           tolerance=pd.Timedelta(minutes=STEP_MIN * 1.5))
    return pd.DataFrame({
        "series_id": 0,
        "level": pd.to_numeric(merged["water_level_cm"], errors="coerce"),
        "rain_wet": (pd.to_numeric(merged["rain_analog"], errors="coerce") / RAIN_ADC_MAX).clip(0, 1),
        "rain_digital": pd.to_numeric(merged["rain_digital"].astype("float64"), errors="coerce"),
    })


class ForecastModel:
    def __init__(self, model_dir=None):
        d = Path(model_dir) if model_dir is not None else Path(__file__).resolve().parent
        with open(d / "model_meta.json", encoding="utf-8") as f:
            self.meta = json.load(f)
        if self.meta["features"] != FEATURES:
            raise RuntimeError("The saved model uses other features than features.py: retrain it.")
        self.model = xgb.XGBClassifier()
        self.model.load_model(str(d / "model.json"))
        self.threshold = float(self.meta["threshold"])
        self.horizon_min = int(self.meta["horizon_min"])

    def predict(self, readings, h_crit, vulnerability):
        """Return {"probability", "alert", "horizon_min"}, or None when there is not enough data."""
        if not readings:
            return None
        grid = to_grid(readings)
        grid["h_crit"] = float(h_crit)
        grid["vulnerability"] = float(vulnerability)
        if grid["level"].notna().sum() < MIN_POINTS or pd.isna(grid["level"].iloc[-1]):
            return None
        if grid["level"].iloc[-1] >= h_crit:
            return {"probability": 1.0, "alert": True, "horizon_min": self.horizon_min}
        x = build_features(grid).iloc[[-1]]           # the newest row only
        p = float(self.model.predict_proba(x)[0, 1])
        return {"probability": round(p, 4), "alert": p >= self.threshold, "horizon_min": self.horizon_min}


def try_load(model_dir=None):
    """None when the model is missing or broken: the caller then runs on the rules only."""
    try:
        return ForecastModel(model_dir)
    except Exception as e:
        log.warning("Forecast model not available (%s): the rules decide alone", e)
        return None