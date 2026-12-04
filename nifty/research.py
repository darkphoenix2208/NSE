"""Assemble evidence, archived signals and event-driven strategy comparisons."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, time, timedelta
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pandas as pd

from .backtest import simulate
from .market import Calendar, INTERVALS, IST, MINUTES, Store
from .model import experiment, features
from .quant import diagnostics, quant_series
from .technical import indicators

ENGINE_VERSION = "1.1.0"


def model_environment():
    versions = [ENGINE_VERSION]
    for package in ("numpy", "pandas", "scikit-learn", "xgboost-cpu", "xgboost", "lightgbm", "hmmlearn"):
        try:
            versions.append(f"{package}={version(package)}")
        except PackageNotFoundError:
            continue
    return "|".join(versions)


def finite(value):
    if isinstance(value, dict):
        return {key: finite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def freshness(interval, stamp, now, calendar):
    if interval in MINUTES:
        local = now.astimezone(IST)
        period = MINUTES[interval]
        if calendar.session(local.date()) and time(9, 15) <= local.time() < time(15, 30):
            grace = timedelta(minutes=max(30, period*2))
            if local - datetime.combine(local.date(), time(9, 15), IST) > grace:
                return "stale" if local-stamp > grace else "delayed"
            return "stale" if stamp < calendar.latest_close(now) else "delayed"
        return "stale" if stamp < calendar.latest_close(now) else "historical"
    if interval == "1d":
        return "stale" if stamp < calendar.latest_close(now) else "historical"
    suffix = "W-FRI" if interval == "1w" else "M"
    expected = calendar.latest_close(now)
    period = pd.Period(expected.date(), freq=suffix)
    end = period.end_time.date()
    while not calendar.session(end):
        end -= timedelta(days=1)
    if end > expected.date():
        period -= 1
        end = period.end_time.date()
        while not calendar.session(end):
            end -= timedelta(days=1)
    return "stale" if stamp.date() < end else "historical"


def with_outcomes(history, bars):
    outcomes = []
    for archived in history:
        position = bars.index.searchsorted(pd.Timestamp(archived["timestamp"]))
        if position < len(bars)-1 and bars.index[position] == pd.Timestamp(archived["timestamp"]):
            change = float(bars.close.iloc[position+1] / bars.close.iloc[position] - 1)
            state = archived["state"]
            probability = archived["model"].get("probability_up")
            outcome = {
                "next_bar": bars.index[position+1].isoformat(), "return": change,
                "direction_correct": (change > 0 if state == "PAPER BUY" else change < 0)
                if state in {"PAPER BUY", "PAPER SELL"} else None,
                "brier_loss": (probability-float(change > 0))**2 if probability is not None else None,
            }
            archived = {**archived, "outcome": outcome}
        outcomes.append(archived)
    return outcomes


def build(store: Store, calendar: Calendar, now: datetime, failures=None, train=True, previous=None,
          indicator_config=None, track_signals=True):
    results = {}
    previous = previous or {}
    runtime = model_environment()
    for interval in INTERVALS:
        bars = store.frame(interval, calendar, now)
        if bars.empty:
            results[interval] = {"status": "unavailable", "bars": [], "history": store.history(interval)}
            continue
        ta = indicators(bars, indicator_config)
        quant = quant_series(bars)
        stamp = bars.index[-1]
        fresh = freshness(interval, stamp, now, calendar)
        identity = hashlib.sha256(repr(sorted((indicator_config or {}).items())).encode() +
                                  pd.util.hash_pandas_object(bars).values.tobytes()).hexdigest()[:16]
        old = previous.get("intervals", {}).get(interval, {})
        if (old.get("data_version") == identity and old.get("model_environment") == runtime
                and old.get("model", {}).get("status") != "training not run"):
            model = old["model"]
        elif train:
            model = experiment(bars, features(bars, ta, quant))
        else:
            model = {"status": "training not run"}
        latest_ta = finite(ta.iloc[-1].to_dict())
        latest_quant = finite(quant.iloc[-1].to_dict())
        model_up = model.get("probability_up")
        votes = {}
        if latest_ta["trend"] not in (None, 0):
            votes["technical trend"] = 1 if latest_ta["trend"] > 0 else -1
        if latest_quant["momentum"] not in (None, 0):
            votes["quantitative momentum"] = 1 if latest_quant["momentum"] > 0 else -1
        if model_up is not None and abs(model_up-.5) >= .1:
            votes["validated model"] = 1 if model_up > .5 else -1
        disagreement = len(set(votes.values())) > 1 or any(
            p < .45 for p in model.get("member_probabilities_uncalibrated", {}).values()
        ) and any(p > .55 for p in model.get("member_probabilities_uncalibrated", {}).values())
        state, reason = "INSUFFICIENT EVIDENCE", "A validated and sufficiently decisive forecast with supporting evidence is required."
        if fresh == "stale":
            reason = "The most recent bar is stale."
        elif interval in (failures or {}) or (interval in {"1w", "1mo"} and "1d" in (failures or {})):
            reason = "The latest provider update failed."
        elif calendar.coverage_year != now.astimezone(IST).year:
            reason = "The current official holiday calendar has not been configured."
        elif disagreement:
            reason = "Research inputs disagree on direction."
        elif len(votes) == 3 and model.get("drift_probability_shift", 1) <= .15:
            state = "PAPER BUY" if model_up > .5 else "PAPER SELL"
            reason = "Technical trend, momentum and the calibrated experimental model agree."
        elif model_up is not None and abs(model_up-.5) < .1:
            state, reason = "PAPER HOLD", "The calibrated probability is near neutral."
        signal = {
            "instrument": "NIFTY 50", "interval": interval, "timestamp": stamp.isoformat(),
            "index_value": float(bars.close.iloc[-1]), "state": state, "technical": latest_ta,
            "quantitative": latest_quant, "model": model, "uncertainty": model.get("uncertainty"),
            "freshness": fresh, "disagreement": bool(disagreement), "votes": votes, "explanation": reason,
            "version": f"{ENGINE_VERSION}-{identity}-{model.get('version', 'baseline')}-{state}-{fresh}",
            "label": "Simulated research",
        }
        if track_signals:
            store.record(signal)
        beginning = max(1, int(len(bars)*.82))
        strategies = {
            "trend_long_flat": (ta.trend > 0),
            "mean_reversion": (quant.z_score < -1),
            "passive_index": pd.Series(True, index=bars.index),
            "cash": pd.Series(False, index=bars.index),
        }
        tests = {name: simulate(bars, decision, beginning=beginning, regimes=quant.regime, interval=interval)
                 for name, decision in strategies.items()} if len(bars) >= 80 else {}
        for test in tests.values():
            test["total_trades"] = len(test["trades"])
            test["trades"] = test["trades"][-100:]
            test["equity"] = test["equity"][-360:]
        chart = [
            {"timestamp": ts.isoformat(), **row.to_dict(), "sma": ta.sma.loc[ts], "ema": ta.ema.loc[ts],
             "bb_upper": ta.bb_upper.loc[ts], "bb_lower": ta.bb_lower.loc[ts],
             "supertrend": ta.supertrend.loc[ts], "regime": quant.regime.loc[ts],
             "anomaly_score": quant.anomaly_score.loc[ts]}
            for ts, row in bars.tail(800).iterrows()
        ]
        results[interval] = {"status": fresh, "data_version": identity, "sample_size": len(bars),
                             "model_environment": runtime,
                             "source": str(bars.source.iloc[-1]), "bars": chart, "signal": signal,
                             "history": with_outcomes(store.history(interval), bars), "model": model, "backtests": tests,
                             "diagnostics": diagnostics(quant)}
    votes = {interval: result["signal"]["state"] for interval, result in results.items() if "signal" in result}
    return finite({
        "instrument": "NIFTY 50", "generated_at": now.astimezone(IST).isoformat(), "intervals": results,
        "failures": failures or {}, "calendar_year": calendar.coverage_year,
        "timeframe_states": votes, "timeframe_disagreement": {"PAPER BUY", "PAPER SELL"}.issubset(votes.values()),
    })


def load_calendar(path: Path | None):
    if path is None:
        path = Path(__file__).with_name("holidays-2026.json")
    from datetime import date
    raw = json.loads(path.read_text())
    current = frozenset(date.fromisoformat(day) for day in raw["holidays"])
    year = int(raw["year"])
    if not current or any(day.year != year for day in current):
        raise ValueError("Holiday file must contain dates from its coverage year")
    days = current | frozenset(date.fromisoformat(day) for day in raw.get("historical_holidays", []))
    return Calendar(days, year)
