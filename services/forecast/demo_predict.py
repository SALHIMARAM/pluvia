"""Shows how to ask the trained model for a prediction. Run:  python demo_predict.py"""
from datetime import datetime, timedelta, timezone

from predict import try_load

model = try_load(".")
if model is None:
    raise SystemExit("No model yet: run  python train.py  first")

now = datetime.now(timezone.utc)


def scene(levels, rain_analog):
    """13 readings, one every 5 minutes, the newest one is 'now'."""
    n = len(levels)
    return [{"time": now - timedelta(minutes=5 * (n - 1 - i)), "water_level_cm": lv,
             "rain_analog": rain_analog, "rain_digital": rain_analog > 150}
            for i, lv in enumerate(levels)]


flood = scene([20 + 8 * i for i in range(13)], rain_analog=900)   # level climbs 8 cm per 5 min, heavy rain
calm = scene([10.0] * 13, rain_analog=0)                           # nothing happens

for name, readings in (("rising fast under heavy rain", flood), ("calm", calm)):
    result = model.predict(readings, h_crit=150.0, vulnerability=0.9)
    print(f"{name:30s} -> {result}")