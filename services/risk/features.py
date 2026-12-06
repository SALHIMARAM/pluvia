"""Features computed from the accepted readings: rate of rise, time to critical, rain. Pure functions."""
from statistics import median

from params import DEFAULT, Params
from quality import minutes_between


def recent_points(points, window_min):
    """Keep the (time, value) points within window_min of the newest one. Points are chronological."""
    if not points:
        return []
    newest = points[-1][0]
    return [p for p in points if minutes_between(p[0], newest) <= window_min]


def rate_of_rise(points, p: Params = DEFAULT):
    """Rise rate in cm per minute (negative = falling), or None with fewer than 2 points.

    points: chronological (time, level_cm) of ACCEPTED readings. The Theil-Sen estimator (median of
    all pairwise slopes) is used because one wrong reading hardly moves it.
    """
    pts = recent_points(points, p.rate_window_min)
    slopes = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dt = minutes_between(pts[i][0], pts[j][0])
            if dt >= 0.5:
                slopes.append((pts[j][1] - pts[i][1]) / dt)
    return median(slopes) if slopes else None


def time_to_critical(level_cm, rate, critical_cm):
    """Minutes until the critical level at the current rate. 0 if already there, None if not rising."""
    if level_cm >= critical_cm:
        return 0.0
    if rate is None or rate <= 0:
        return None
    return (critical_cm - level_cm) / rate


def rain_intensity(rain_analog, p: Params = DEFAULT):
    """0 (dry) to 1 (soaked), or None when the node sent no analog value."""
    if rain_analog is None:
        return None
    return max(0.0, min(1.0, rain_analog / p.rain_analog_max))


def is_raining(reading, p: Params = DEFAULT) -> bool:
    if reading.get("rain_digital"):
        return True
    intensity = rain_intensity(reading.get("rain_analog"), p)
    return intensity is not None and intensity >= p.rain_analog_min


def rained_recently(readings, p: Params = DEFAULT) -> bool:
    """True if any of the readings (chronological) within rain_window_min of the newest shows rain."""
    if not readings:
        return False
    newest = readings[-1]["time"]
    return any(is_raining(r, p) for r in readings
               if minutes_between(r["time"], newest) <= p.rain_window_min)
