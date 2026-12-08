from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from features import FEATURES, build_features
from predict import ForecastModel, to_grid, try_load
from simulate import simulate_dataset, simulate_storm
from train import best_threshold, split_by_storm, train

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def series(levels, rain=None, h_crit=100.0):
    n = len(levels)
    return pd.DataFrame({
        "series_id": 0, "level": levels,
        "rain_wet": rain if rain is not None else [0.0] * n,
        "rain_digital": [1.0 if (rain and r > 0.15) else 0.0 for r in (rain or [0.0] * n)],
        "h_crit": h_crit, "vulnerability": 0.5,
    })


def readings(levels, rain_analog=0, step_min=5):
    return [{"time": T0 + timedelta(minutes=step_min * i), "water_level_cm": lv,
             "rain_analog": rain_analog, "rain_digital": rain_analog > 150}
            for i, lv in enumerate(levels)]


# ---------- features ----------
def test_features_rise_speed_and_eta():
    x = build_features(series([10.0, 12.0, 14.0, 16.0], h_crit=100.0))
    last = x.iloc[-1]
    assert list(x.columns) == FEATURES
    assert last["rate5"] == pytest.approx(0.4)        # 2 cm in 5 minutes
    assert last["rate10"] == pytest.approx(0.4)
    assert last["accel"] == pytest.approx(0.0)
    assert last["remaining_cm"] == pytest.approx(84.0)
    assert last["eta_min"] == pytest.approx(84.0 / 0.4)


def test_features_flat_level_has_no_eta():
    x = build_features(series([10.0] * 5))
    assert x.iloc[-1]["eta_min"] == 999.0


def test_features_rain_windows():
    rain = [0.0] * 10 + [0.5, 0.5, 0.5]
    last = build_features(series([10.0] * 13, rain=rain)).iloc[-1]
    assert last["rain_now"] == 0.5
    assert last["rain_sum_15"] == pytest.approx(1.5)
    assert last["rain_sum_60"] == pytest.approx(1.5)
    assert last["rain_duty_30"] == pytest.approx(3 / 6)


def test_features_missing_values_stay_missing():
    last = build_features(series([10.0, np.nan, 14.0])).iloc[-1]
    assert np.isnan(last["rate5"])
    assert np.isnan(last["eta_min"])


# ---------- simulation ----------
def test_labels_match_the_true_level():
    df = simulate_dataset(150, seed=1)
    for _, s in df.groupby("series_id"):
        s = s.set_index("t")
        for t in s.index[:-6]:
            future = s.loc[t + 1:t + 6, "true_level"]
            assert s.loc[t, "label"] == int((future >= s.loc[t, "h_crit"]).any())
    valid = df[df["valid"]]
    assert (valid["true_level"] < valid["h_crit"]).all()   # never train on "already critical"
    assert valid["t"].min() >= 12                            # the warm-up is skipped
    assert 0.0 < valid["label"].mean() < 0.10                # floods exist but are rare


def test_simulation_is_repeatable():
    a = simulate_storm(np.random.default_rng(5), 0)
    b = simulate_storm(np.random.default_rng(5), 0)
    pd.testing.assert_frame_equal(a, b)


def test_split_keeps_whole_storms_together_and_in_time_order():
    df = simulate_dataset(100, seed=2)
    tr, va, te = split_by_storm(df)
    assert set(tr["series_id"]).isdisjoint(va["series_id"])
    assert set(va["series_id"]).isdisjoint(te["series_id"])
    assert tr["series_id"].max() < va["series_id"].min() <= va["series_id"].max() < te["series_id"].min()


def test_best_threshold_separates_the_classes():
    y = np.array([0] * 50 + [1] * 10)
    p = np.array([0.1] * 50 + [0.9] * 10)
    assert 0.1 <= best_threshold(y, p) <= 0.9


# ---------- grid ----------
def test_grid_has_13_points_ending_at_the_newest_reading():
    grid = to_grid(readings([10.0 + i for i in range(80)], step_min=1))   # 80 minutes, one reading per minute
    assert len(grid) == 13
    assert grid["level"].iloc[-1] == 89.0
    assert grid["level"].notna().all()


def test_grid_marks_old_data_as_missing():
    old = readings([10.0, 11.0, 12.0])
    old.append({"time": T0 + timedelta(minutes=120), "water_level_cm": 30.0,
                "rain_analog": 0, "rain_digital": False})
    grid = to_grid(old)
    assert grid["level"].iloc[-1] == 30.0
    assert grid["level"].iloc[:-1].isna().all()


def test_grid_accepts_text_timestamps_and_missing_fields():
    r = [{"time": (T0 + timedelta(minutes=5 * i)).isoformat(), "water_level_cm": 10.0 + i,
          "rain_analog": None, "rain_digital": None} for i in range(5)]
    grid = to_grid(r)
    assert grid["rain_wet"].isna().all()


# ---------- training and prediction (small model, trained once) ----------
@pytest.fixture(scope="module")
def model(tmp_path_factory):
    folder = tmp_path_factory.mktemp("model")
    train(n_storms=600, out_dir=folder, verbose=False)
    return ForecastModel(folder), folder


def test_training_saves_model_and_metadata(model):
    _, folder = model
    assert (folder / "model.json").exists() and (folder / "model_meta.json").exists()
    m = ForecastModel(folder)
    assert m.meta["features"] == FEATURES
    assert 0.0 < m.threshold < 1.0
    assert "SYNTHETIC" in m.meta["data"]
    assert len(m.meta["metrics_event_level"]) == 3


def test_default_model_path_is_relative_to_predict_module(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    model = ForecastModel()

    assert model.horizon_min == 30


def test_flood_scene_scores_higher_than_calm_scene(model):
    m, _ = model
    rising = readings([20.0 + 8 * i for i in range(13)], rain_analog=900)   # fast rise under heavy rain
    calm = readings([10.0] * 13, rain_analog=0)
    p_flood = m.predict(rising, h_crit=150.0, vulnerability=0.9)
    p_calm = m.predict(calm, h_crit=150.0, vulnerability=0.9)
    assert p_flood["probability"] > 0.5
    assert p_calm["probability"] < 0.1
    assert p_flood["alert"] is True and p_calm["alert"] is False
    assert p_flood["horizon_min"] == 30


def test_prediction_survives_missing_values(model):
    m, _ = model
    r = readings([20.0 + 8 * i for i in range(13)], rain_analog=900)
    r[5]["water_level_cm"] = None
    r[8]["rain_analog"] = None
    out = m.predict(r, h_crit=150.0, vulnerability=0.9)
    assert out is not None and 0.0 <= out["probability"] <= 1.0


def test_no_prediction_without_enough_history(model):
    m, _ = model
    assert m.predict([], 150.0, 0.5) is None
    assert m.predict(readings([20.0]), 150.0, 0.5) is None
    assert m.predict(readings([20.0, 21.0]), 150.0, 0.5) is None


def test_already_critical_is_certain(model):
    m, _ = model
    out = m.predict(readings([100.0, 120.0, 160.0]), h_crit=150.0, vulnerability=0.5)
    assert out["probability"] == 1.0 and out["alert"] is True


def test_missing_model_means_no_model_not_a_crash(tmp_path):
    assert try_load(tmp_path) is None