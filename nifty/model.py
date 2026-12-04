"""Next-bar direction experiments with purged chronological partitions."""
from __future__ import annotations

import hashlib
from importlib.metadata import version as package_version

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, precision_score, recall_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .quant import block_means

SEED = 50
FEATURE_VERSION = "1"


def features(bars, technical, quant):
    close = bars.close
    frame = pd.DataFrame(index=close.index)
    for key in ("sma", "ema", "support", "resistance", "supertrend", "cloud_a", "cloud_b"):
        frame[f"{key}_distance"] = close / technical[key] - 1
    for key in ("rsi", "adx", "stoch_k", "roc", "trend"):
        frame[key] = technical[key]
    frame["atr_scaled"] = technical.atr / close
    frame["macd_scaled"] = technical.macd_hist / close
    for key in ("z_score", "momentum", "volatility_forecast", "autocorrelation", "anomaly_score", "change_score"):
        frame[key] = quant[key]
    for lag in (0, 1, 3):
        frame[f"return_lag_{lag}"] = quant.log_return.shift(lag)
    return frame.replace([np.inf, -np.inf], np.nan)


def partitions(size: int):
    selection_end, calibration_end, test_start = (int(size * f) for f in (.65, .78, .82))
    cuts = [int(selection_end * f) for f in (.55, .70, .85, 1)]
    walks = [(slice(None, left-1), slice(left, right-1)) for left, right in zip(cuts, cuts[1:])]
    return walks, slice(None, selection_end-1), slice(selection_end, calibration_end-1), slice(test_start, size)


def model_factories():
    def logistic():
        return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                             StandardScaler(), LogisticRegression(C=.25, random_state=SEED))
    def statistical():
        return make_pipeline(SimpleImputer(strategy="constant", fill_value=0),
                             LogisticRegression(C=.25, random_state=SEED))
    choices = {
        "logistic": (logistic, None),
        "random_forest": (lambda: make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                             RandomForestClassifier(n_estimators=80, max_depth=4, min_samples_leaf=15,
                                                    random_state=SEED, n_jobs=1)), None),
        "autoregressive_direction": (statistical, ["return_lag_0", "return_lag_1", "return_lag_3"]),
    }
    try:
        from xgboost import XGBClassifier
        choices["xgboost"] = (lambda: XGBClassifier(n_estimators=65, max_depth=2, learning_rate=.06,
                                                    random_state=SEED, n_jobs=1), None)
    except ImportError:
        pass
    try:
        from lightgbm import LGBMClassifier
        choices["lightgbm"] = (lambda: LGBMClassifier(n_estimators=65, max_depth=3, num_leaves=7,
                                                      random_state=SEED, n_jobs=1, verbosity=-1), None)
    except ImportError:
        pass
    return choices


def experiment(bars: pd.DataFrame, frame: pd.DataFrame) -> dict:
    if len(bars) < 320:
        return {"status": "insufficient observations", "minimum_bars": 320, "samples": len(bars)}
    label = (bars.close.shift(-1) > bars.close).iloc[:-1].astype(int)
    x = frame.iloc[:-1]
    walks, train, calibration, test = partitions(len(x))
    if label.iloc[train].nunique() != 2 or label.iloc[calibration].nunique() != 2:
        return {"status": "insufficient class diversity", "samples": len(x)}
    choices = model_factories()
    hmm = None
    try:
        import hmmlearn
        from .hmm import estimates as hmm
    except ImportError:
        pass
    scores = {key: [] for key in (*choices, "ensemble", "base_rate", "momentum")}
    if hmm is not None:
        scores["gaussian_hmm"] = []
    for dev, val in walks:
        y = label.iloc[val]
        p = {}
        for key, (factory, cols) in choices.items():
            if label.iloc[dev].nunique() < 2:
                return {"status": "insufficient walk-forward class diversity"}
            inputs = x if cols is None else x[cols]
            p[key] = factory().fit(inputs.iloc[dev], label.iloc[dev]).predict_proba(inputs.iloc[val])[:, 1]
        if hmm is not None:
            p["gaussian_hmm"] = hmm(x, dev)[val]
        p["ensemble"] = np.mean(list(p.values()), axis=0)
        p["base_rate"] = np.full(len(y), label.iloc[dev].mean())
        p["momentum"] = np.where(x.iloc[val].return_lag_0 > 0, .55, .45)
        for key, estimates in p.items():
            scores[key].append(brier_score_loss(y, estimates))
    means = {k: float(np.mean(v)) for k, v in scores.items()}
    winner = min(means, key=means.get)
    predictors = {}
    importances = {}
    for key, (factory, cols) in choices.items():
        if key != winner and winner != "ensemble":
            continue
        inputs = frame if cols is None else frame[cols]
        model = factory().fit(inputs.iloc[train], label.iloc[train])
        predictors[key] = model.predict_proba(inputs)[:, 1]
        estimator = model[-1] if hasattr(model, "steps") else model
        values = getattr(estimator, "feature_importances_", None)
        if hasattr(estimator, "coef_"):
            values = np.abs(estimator.coef_[0])
        if values is not None:
            importances[key] = dict(sorted(zip(inputs.columns, map(float, values)), key=lambda pair: -pair[1]))
    if hmm is not None and winner in {"gaussian_hmm", "ensemble"}:
        predictors["gaussian_hmm"] = hmm(frame, train)
    baseline = float(label.iloc[train].mean())
    raw = predictors.get(winner)
    if winner == "ensemble":
        raw = np.mean(list(predictors.values()), axis=0)
    if winner == "momentum":
        raw = np.where(frame.return_lag_0 > 0, .55, .45)
    if raw is None:
        raw = np.full(len(frame), baseline)
    logit = np.log(np.clip(raw, .001, .999)/np.clip(1-raw, .001, .999)).reshape(-1, 1)
    calibrated = LogisticRegression(C=1, random_state=SEED).fit(logit[calibration], label.iloc[calibration])
    p = calibrated.predict_proba(logit)[:, 1] if winner != "base_rate" else raw
    y = label.iloc[test].to_numpy()
    holdout = p[:-1][test]
    momentum = np.where(x.iloc[test].return_lag_0 > 0, .55, .45)
    comparison = (baseline-y)**2 - (holdout-y)**2
    ci = block_means(comparison)
    momentum_ci = block_means((momentum-y)**2 - (holdout-y)**2)
    improvement = (winner != "base_rate" and ci is not None and ci[0] > 0 and
                   (winner == "momentum" or (momentum_ci is not None and momentum_ci[0] > 0)))
    version = hashlib.sha256((FEATURE_VERSION + winner + repr(sorted(scores)) +
                              package_version("scikit-learn")).encode() +
                             pd.util.hash_pandas_object(bars[["open", "high", "low", "close"]]).values.tobytes()).hexdigest()[:16]
    prediction = float(p[-1]) if improvement else None
    return {
        "status": "validated sample improvement" if improvement else "baseline improvement unconfirmed",
        "version": version, "candidate": winner, "candidate_brier": means, "test_samples": len(y),
        "test_first_timestamp": x.index[test.start].isoformat(), "test_brier": float(np.mean((holdout-y)**2)),
        "baseline_brier": float(np.mean((baseline-y)**2)), "brier_improvement_interval": ci,
        "momentum_brier": float(np.mean((momentum-y)**2)), "momentum_improvement_interval": momentum_ci,
        "accuracy": float(accuracy_score(y, holdout >= .5)),
        "precision": float(precision_score(y, holdout >= .5, zero_division=0)),
        "recall": float(recall_score(y, holdout >= .5, zero_division=0)),
        "observed_test_up_rate": float(y.mean()), "drift_probability_shift": abs(float(holdout.mean()-p[calibration].mean())),
        "probability_up": prediction, "uncertainty": 1-2*abs(prediction-.5) if prediction is not None else None,
        "feature_importance": importances,
        "member_probabilities_uncalibrated": {k: float(v[-1]) for k, v in predictors.items()},
    }
