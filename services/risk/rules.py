"""The four-level rule engine with hysteresis. Pure functions: no database, no MQTT.

Levels: normal < watch < warning < critical.

Going UP (immediate once confirmed):
  - by water height: the level is at or above the watch, warning or critical threshold in each of the
    last `confirm_readings` accepted readings (one noisy reading is not enough);
  - by rise rate (early warning, never above "warning"): rising at least `rise_rate_watch` cm/min and
    (rain recently or already above the watch height) -> watch; and the critical level is expected within
    `eta_warning_min` minutes -> warning. Only a measured height can reach "critical".
Going DOWN (slow, one threshold at a time):
  - the level must be `hysteresis_cm` below the threshold of the current level, and the rise rate must be
    below `rate_clear_factor` x `rise_rate_watch`. This avoids flapping around a threshold.
"""
from dataclasses import dataclass

from params import DEFAULT, Params

LEVELS = ("normal", "watch", "warning", "critical")
RANK = {name: i for i, name in enumerate(LEVELS)}


@dataclass(frozen=True)
class Thresholds:
    watch_cm: float
    warning_cm: float
    critical_cm: float
    rise_rate_watch: float = 2.0   # cm per minute
    hysteresis_cm: float = 3.0

    def enter(self, level: str) -> float:
        return {"watch": self.watch_cm, "warning": self.warning_cm, "critical": self.critical_cm}[level]


@dataclass(frozen=True)
class Decision:
    level: str
    reason: str


def level_by_height(level_cm: float, th: Thresholds) -> str:
    if level_cm >= th.critical_cm:
        return "critical"
    if level_cm >= th.warning_cm:
        return "warning"
    if level_cm >= th.watch_cm:
        return "watch"
    return "normal"


def level_by_rate(rate, eta, rain_recent, level_cm, th: Thresholds, n_points, p: Params = DEFAULT) -> str:
    """Early-warning level from the rise rate. Capped at "warning" on purpose."""
    if rate is None or n_points < p.rate_min_points or rate < th.rise_rate_watch:
        return "normal"
    if eta is not None and eta <= p.eta_warning_min:
        return "warning"
    if rain_recent or level_cm >= th.watch_cm:
        return "watch"
    return "normal"


def _can_drop(level_name, level_cm, rate, th: Thresholds, p: Params) -> bool:
    below = level_cm < th.enter(level_name) - th.hysteresis_cm
    calm = rate is None or rate < th.rise_rate_watch * p.rate_clear_factor
    return below and calm


def decide(prev_level, levels, rate, eta, rain_recent, th: Thresholds, n_points, p: Params = DEFAULT) -> Decision:
    """New level from the previous level and the accepted water levels (chronological, newest last)."""
    latest = levels[-1]
    confirmed = min(RANK[level_by_height(x, th)] for x in levels[-p.confirm_readings:])
    by_rate = RANK[level_by_rate(rate, eta, rain_recent, latest, th, n_points, p)]
    candidate = max(confirmed, by_rate)

    prev = RANK[prev_level]
    new = candidate
    if candidate < prev:  # lower than before: only go down when clearly below (hysteresis)
        new = prev
        while new > candidate and _can_drop(LEVELS[new], latest, rate, th, p):
            new -= 1

    parts = [f"water level {latest:.0f} cm (watch {th.watch_cm:g}, warning {th.warning_cm:g}, "
             f"critical {th.critical_cm:g})"]
    if rate is not None:
        trend = "rising" if rate > 0.05 else "falling" if rate < -0.05 else "stable"
        parts.append(f"{trend} {abs(rate):.1f} cm/min")
    if eta is not None and 0 < eta <= 120:
        parts.append(f"critical level expected in about {eta:.0f} min")
    if rain_recent:
        parts.append("rain detected")
    if by_rate > confirmed and new == by_rate:
        parts.append("early warning from the rise rate")
    above = RANK[level_by_height(latest, th)]
    if above > confirmed and above > new:
        parts.append(f"latest reading is above the {LEVELS[above]} threshold, waiting for confirmation")
    if new > candidate:
        parts.append(f"keeping {LEVELS[new]} until the level falls {th.hysteresis_cm:g} cm below its threshold")
    return Decision(LEVELS[new], "; ".join(parts))
