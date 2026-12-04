"""Descriptive research and dependence-aware uncertainty estimates."""
from __future__ import annotations

import numpy as np
import pandas as pd


def block_means(values, seed=50, draws=400, block=10):
    values = np.asarray(values, dtype=float)
    if len(values) < 2 * block:
        return None
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, len(values) - block + 1, (draws, int(np.ceil(len(values)/block))))
    samples = values[(starts[..., None] + np.arange(block)).reshape(draws, -1)[:, :len(values)]]
    return np.quantile(samples.mean(axis=1), [0.025, 0.975]).tolist()


def quant_series(bars: pd.DataFrame) -> pd.DataFrame:
    c = bars.close
    r = np.log(c).diff()
    recent = c.rolling(20)
    volatility = r.rolling(20).std()
    strength = c.diff(20).abs() / c.diff().abs().rolling(20).sum().replace(0, np.nan)
    ratio = volatility / r.rolling(90).std().replace(0, np.nan)
    regime = pd.Series("uncertain", index=c.index)
    valid = ratio.notna() & strength.notna()
    regime.loc[valid] = np.select([ratio[valid] > 1.5, strength[valid] > .35], ["volatile", "trending"], "sideways")
    prior = r.shift().rolling(40)
    anomaly = ((r - prior.mean()) / prior.std().replace(0, np.nan))
    split = r.rolling(15).mean() - r.shift(15).rolling(15).mean()
    change_score = split / (r.rolling(30).std().replace(0, np.nan) * np.sqrt(2/15))
    return pd.DataFrame({
        "log_return": r, "z_score": (c-recent.mean()) / recent.std().replace(0, np.nan),
        "mean_reversion": -(c/recent.mean()-1), "momentum": c.pct_change(20),
        "volatility_forecast": np.sqrt(r.pow(2).ewm(alpha=.06, adjust=False, min_periods=20).mean()),
        "autocorrelation": r.rolling(60).corr(r.shift()), "anomaly_score": anomaly,
        "change_score": change_score, "trend_efficiency": strength, "regime": regime
    })


def diagnostics(series: pd.DataFrame) -> dict:
    r = series.log_return.dropna().to_numpy()
    if len(r) < 40:
        return {}
    rng = np.random.default_rng(50)
    starts = rng.integers(0, len(r)-5+1, (1000, 2))
    paths = r[(starts[..., None]+np.arange(5))].sum(axis=(1, 2))
    result = {
        "return_quantiles": np.quantile(r, [.05, .5, .95]).tolist(),
        "ten_bar_return_scenarios": np.quantile(np.expm1(paths), [.05, .5, .95]).tolist(),
        "mean_log_return_interval": block_means(r),
        "pattern": {},
    }
    forward = series.log_return.shift(-1)
    for regime, mask in series.groupby("regime").groups.items():
        values = forward.loc[mask].dropna()
        result["pattern"][regime] = {"count": len(values), "mean_next_log_return": float(values.mean()) if len(values) else None}
    return result
