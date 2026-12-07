"""Train the 30-minute flood forecast. Run:  python train.py

Steps: 1) invent storms  2) split by storm (never mix a storm across the split)
3) train XGBoost  4) choose the alert threshold  5) compare with simple rules  6) save.
"""
import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, precision_recall_curve

from features import FEATURES, HORIZON_STEPS, STEP_MIN, build_features
from simulate import simulate_dataset

MODEL_FILE = "model.json"
META_FILE = "model_meta.json"


def split_by_storm(df, train=0.70, val=0.15):
    """Storms are in time order. Train on the oldest, validate on the next, test on the newest."""
    n = df["series_id"].max() + 1
    a, b = int(n * train), int(n * (train + val))
    sid = df["series_id"]
    return df[sid < a], df[(sid >= a) & (sid < b)], df[sid >= b]


def prepare(df):
    """Features for every row, then keep only rows where a prediction makes sense."""
    X = build_features(df)
    keep = df["valid"].to_numpy()
    return X[keep], df.loc[keep, "label"].to_numpy(), df[keep]


def best_threshold(y_true, proba, beta=2.0):
    """Pick the threshold with the best F-beta score. beta=2 values catching floods
    (recall) twice as much as avoiding false alarms (precision)."""
    precision, recall, thresholds = precision_recall_curve(y_true, proba)
    p, r = precision[:-1], recall[:-1]
    fbeta = np.where(p + r > 0, (1 + beta**2) * p * r / (beta**2 * p + r + 1e-12), 0.0)
    return float(thresholds[int(np.argmax(fbeta))])


def event_report(rows, alert, name):
    """Storm-level view: did we warn BEFORE the water reached the critical level, and how early?"""
    rows = rows.assign(alert=np.asarray(alert, dtype=bool))
    detected, leads, false_alarms, n_cross, n_safe = 0, [], 0, 0, 0
    for _, s in rows.groupby("series_id"):
        fired = s.loc[s["alert"], "t"]
        if s["_crossing_t"].iloc[0] >= 0:
            n_cross += 1
            fired_before = fired[fired < s["_crossing_t"].iloc[0]]
            if len(fired_before):
                detected += 1
                leads.append((s["_crossing_t"].iloc[0] - fired_before.min()) * STEP_MIN)
        else:
            n_safe += 1
            false_alarms += int(len(fired) > 0)
    return {
        "method": name,
        "floods": n_cross,
        "detected": detected,
        "detection_rate": round(detected / max(n_cross, 1), 3),
        "mean_lead_min": round(float(np.mean(leads)), 1) if leads else 0.0,
        "safe_storms": n_safe,
        "false_alarm_storms": false_alarms,
        "false_alarm_rate": round(false_alarms / max(n_safe, 1), 3),
    }


def add_crossing_time(full, rows):
    """For each storm: the step where the TRUE level first reaches the critical level (-1 = never)."""
    first = (full[full["true_level"] >= full["h_crit"]].groupby("series_id")["t"].min())
    return rows.assign(_crossing_t=rows["series_id"].map(first).fillna(-1).astype(int))


def train(n_storms=3000, seed=42, out_dir=".", verbose=True):
    df = simulate_dataset(n_storms, seed)
    tr, va, te = split_by_storm(df)
    X_tr, y_tr, _ = prepare(tr)
    X_va, y_va, _ = prepare(va)
    X_te, y_te, rows_te = prepare(te)

    pos, neg = int(y_tr.sum()), int((y_tr == 0).sum())
    if verbose:
        print(f"train rows: {len(y_tr)}  floods-to-come: {pos} ({pos / len(y_tr):.2%})")

    model = xgb.XGBClassifier(
        n_estimators=400,            # up to 400 small trees...
        learning_rate=0.05,          # ...each one corrects the mistakes of the previous ones, gently
        max_depth=4,                 # each tree asks at most 4 questions in a row
        subsample=0.8,               # every tree sees a random 80% of the rows
        colsample_bytree=0.8,        # ...and a random 80% of the columns (less overfitting)
        scale_pos_weight=neg / max(pos, 1),   # floods are rare: make them count more
        eval_metric="aucpr",
        early_stopping_rounds=30,    # stop when the validation score stops improving
        random_state=seed,
        n_jobs=1,
    )
    model.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], verbose=False)

    proba_va = model.predict_proba(X_va)[:, 1]
    threshold = best_threshold(y_va, proba_va)
    proba_te = model.predict_proba(X_te)[:, 1]

    pred = proba_te >= threshold
    tp = int((pred & (y_te == 1)).sum())
    fp = int((pred & (y_te == 0)).sum())
    fn = int((~pred & (y_te == 1)).sum())
    row_metrics = {
        "pr_auc": round(float(average_precision_score(y_te, proba_te)), 3),
        "precision": round(tp / max(tp + fp, 1), 3),
        "recall": round(tp / max(tp + fn, 1), 3),
        "threshold": round(threshold, 3),
    }

    rows = add_crossing_time(te, rows_te)
    X_rows = X_te.loc[rows.index]
    comparison = [
        event_report(rows, pred, "XGBoost"),
        event_report(rows, (X_rows["level_frac"] >= 0.75).to_numpy(), "Rule: level >= 75% of critical"),
        event_report(rows, (X_rows["eta_min"] <= 30).to_numpy(), "Estimate: overflow in <= 30 min"),
    ]

    out = str(out_dir).rstrip("/\\") or "."
    model.save_model(f"{out}/{MODEL_FILE}")
    meta = {
        "features": FEATURES,
        "threshold": threshold,
        "horizon_min": HORIZON_STEPS * STEP_MIN,
        "step_min": STEP_MIN,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "xgboost_version": xgb.__version__,
        "data": "SYNTHETIC storms (not real measurements)",
        "metrics_row_level": row_metrics,
        "metrics_event_level": comparison,
    }
    with open(f"{out}/{META_FILE}", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    if verbose:
        print("\nBest iteration:", model.best_iteration)
        print("\nRow level (test storms):", row_metrics)
        print("\nStorm level (test storms):")
        print(pd.DataFrame(comparison).to_string(index=False))
        imp = pd.Series(model.feature_importances_, index=FEATURES).sort_values(ascending=False)
        print("\nWhat the model looks at (importance):")
        print(imp.round(3).to_string())
        print(f"\nSaved {out}/{MODEL_FILE} and {out}/{META_FILE}")
    return model, meta


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    train(n_storms=n)