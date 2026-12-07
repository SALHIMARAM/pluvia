"""Synthetic storms: invented but physically plausible data to train on.

Each 'storm' is 8 hours (96 steps of 5 minutes) at one site. The TRUE water level follows
the rain with a delay; what the model gets to see is the NOISY measurement.
The label is computed from the TRUE level, so the model learns to see through the noise.
"""
import numpy as np
import pandas as pd

from features import HORIZON_STEPS, STEP_MIN, WARMUP_STEPS

STEPS = 96


def simulate_storm(rng, storm_id):
    h_crit = rng.uniform(80, 150)                       # critical level of this site (cm)
    vulnerability = rng.uniform(0.3, 1.0)
    gain = 0.12 + 0.45 * vulnerability * rng.uniform(0.7, 1.3)   # cm of runoff per step per mm/h
    decay = rng.uniform(0.03, 0.09)                     # how fast the water drains away
    lag = int(rng.integers(0, 4))                       # steps between rain and level rise
    base = rng.uniform(3, 15)                           # normal level without rain

    kind = rng.choice(["dry", "light", "moderate", "heavy"], p=[0.25, 0.25, 0.30, 0.20])
    peak = {"dry": 0.0, "light": rng.uniform(2, 8),
            "moderate": rng.uniform(10, 30), "heavy": rng.uniform(35, 90)}[kind]
    start = int(rng.integers(14, 40))
    duration = int(rng.integers(6, 30))

    idx = np.arange(STEPS)
    shape = np.where((idx >= start) & (idx < start + duration),
                     np.sin(np.pi * (idx - start) / duration) ** 2, 0.0)
    rain = peak * shape * rng.gamma(20, 1 / 20, STEPS)  # mm/h, a bit irregular

    true_level = np.zeros(STEPS)
    level = base
    for t in range(STEPS):
        inflow = gain * rain[t - lag] if t >= lag else 0.0
        level = min(level + inflow - decay * (level - base), 1.5 * h_crit)
        true_level[t] = level

    # ---- what the sensors report (noise, spikes, stuck values, lost packets) ----
    measured = true_level + rng.normal(0, 0.6, STEPS)
    spikes = rng.random(STEPS) < 0.01
    measured[spikes] += rng.choice([-1, 1], spikes.sum()) * rng.uniform(30, 80, spikes.sum())
    if rng.random() < 0.15:                             # a stuck sensor for 30 minutes
        s = int(rng.integers(20, STEPS - 10))
        measured[s:s + 6] = measured[s]
    measured[rng.random(STEPS) < 0.02] = np.nan         # lost packets

    rain_wet = np.clip(rain / 40 + rng.normal(0, 0.03, STEPS), 0, 1)
    if rng.random() < 0.10:                             # FALSE RAIN: condensation, sprinkler...
        s = int(rng.integers(5, STEPS - 10))
        rain_wet[s:s + int(rng.integers(2, 7))] += 0.6
        rain_wet = np.clip(rain_wet, 0, 1)
    rain_digital = (rain_wet > 0.15).astype(float)

    # ---- label: will the TRUE level reach h_crit within the next 30 minutes? ----
    crossed = true_level >= h_crit
    label = np.zeros(STEPS, dtype=int)
    for t in range(STEPS - HORIZON_STEPS):
        label[t] = int(crossed[t + 1:t + 1 + HORIZON_STEPS].any())
    valid = (idx >= WARMUP_STEPS) & (idx < STEPS - HORIZON_STEPS) & ~crossed

    return pd.DataFrame({
        "series_id": storm_id, "t": idx, "kind": kind, "h_crit": h_crit,
        "vulnerability": vulnerability, "true_level": true_level, "level": measured,
        "rain_wet": rain_wet, "rain_digital": rain_digital, "label": label, "valid": valid,
    })


def simulate_dataset(n_storms=3000, seed=42):
    rng = np.random.default_rng(seed)
    return pd.concat([simulate_storm(rng, i) for i in range(n_storms)], ignore_index=True)