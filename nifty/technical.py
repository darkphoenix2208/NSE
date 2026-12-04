"""Causal technical indicators for completed index bars, without index volume."""
from __future__ import annotations

import numpy as np
import pandas as pd


def wilder(series: pd.Series, n: int) -> pd.Series:
    values = series.dropna()
    if len(values) < n:
        return pd.Series(np.nan, index=series.index)
    seed = pd.Series([values.iloc[:n].mean()], index=values.index[n-1:n])
    return pd.concat([seed, values.iloc[n:]]).ewm(alpha=1/n, adjust=False).mean().reindex(series.index)


def validate_config(config: dict) -> dict:
    singles = {"sma", "ema", "rsi", "atr", "adx", "roc", "levels", "trend", "momentum"}
    groups = {"macd": 3, "bollinger": 2, "supertrend": 2, "stochastic": 2, "ichimoku": 4}
    if not isinstance(config, dict) or not config.keys() <= singles | groups.keys():
        raise ValueError("Unknown indicator settings")
    for key, value in config.items():
        if key in groups and (not isinstance(value, (tuple, list)) or len(value) != groups[key]):
            raise ValueError(f"Invalid tuple for {key}")
        periods = [value] if key in singles else value
        for i, period in enumerate(periods):
            multiplier = key in {"bollinger", "supertrend"} and i == 1
            if multiplier:
                if type(period) not in {int, float} or not 0 < period <= 20:
                    raise ValueError(f"{key} multiplier must be greater than 0 and at most 20")
            elif type(period) is not int or not 1 <= period <= 1000:
                raise ValueError(f"{key} period must be an integer from 1 to 1000")
    if "macd" in config and config["macd"][0] >= config["macd"][1]:
        raise ValueError("MACD fast period must be shorter than the slow period")
    return config


def indicators(bars: pd.DataFrame, config: dict | None = None) -> pd.DataFrame:
    cfg = validate_config({} if config is None else config)
    c, h, l = bars.close, bars.high, bars.low
    out = pd.DataFrame(index=c.index)
    for name, default in (("sma", 20), ("ema", 20)):
        n = cfg.get(name, default)
        out[name] = c.rolling(n).mean() if name == "sma" else c.ewm(span=n, adjust=False, min_periods=n).mean()
    change = c.diff()
    n = cfg.get("rsi", 14)
    gain, loss = wilder(change.clip(lower=0), n), wilder(-change.clip(upper=0), n)
    out["rsi"] = (100 * gain / (gain + loss)).mask((gain == 0) & (loss == 0), 50)
    fast, slow, signal = cfg.get("macd", (12, 26, 9))
    out["macd"] = c.ewm(span=fast, adjust=False, min_periods=fast).mean() - c.ewm(
        span=slow, adjust=False, min_periods=slow).mean()
    out["macd_signal"] = out.macd.ewm(span=signal, adjust=False, min_periods=signal).mean()
    out["macd_hist"] = out.macd - out.macd_signal
    n, width = cfg.get("bollinger", (20, 2))
    out["bb_mid"] = c.rolling(n).mean()
    band = width * c.rolling(n).std(ddof=0)
    out["bb_upper"], out["bb_lower"] = out.bb_mid + band, out.bb_mid - band
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    out["atr"] = wilder(tr, cfg.get("atr", 14))
    n = cfg.get("adx", 14)
    up, down = h.diff(), -l.diff()
    plus = wilder(up.where((up > down) & (up > 0), 0).where(up.notna()), n)
    minus = wilder(down.where((down > up) & (down > 0), 0).where(down.notna()), n)
    dx = (100 * (plus-minus).abs() / (plus+minus)).mask((plus == 0) & (minus == 0), 0)
    out["adx"] = wilder(dx, n)
    n, factor = cfg.get("supertrend", (10, 3))
    spread = factor * wilder(tr, n)
    mid = (h+l)/2
    upper, lower, trend = np.nan, np.nan, -1
    levels = []
    for hi, lo, close, previous in zip(mid+spread, mid-spread, c, c.shift()):
        if np.isnan(hi):
            levels.append(np.nan)
            continue
        upper = hi if np.isnan(upper) or hi < upper or previous > upper else upper
        lower = lo if np.isnan(lower) or lo > lower or previous < lower else lower
        if trend == -1 and close > upper:
            trend = 1
        elif trend == 1 and close < lower:
            trend = -1
        levels.append(lower if trend == 1 else upper)
    out["supertrend"] = levels
    n, smooth = cfg.get("stochastic", (14, 3))
    floor, ceiling = l.rolling(n).min(), h.rolling(n).max()
    out["stoch_k"] = 100 * (c-floor) / (ceiling-floor).replace(0, np.nan)
    out["stoch_d"] = out.stoch_k.rolling(smooth).mean()
    out["roc"] = 100 * c.pct_change(cfg.get("roc", 12))
    fast, slow, long, shift = cfg.get("ichimoku", (9, 26, 52, 26))
    midrange = lambda length: (h.rolling(length).max() + l.rolling(length).min()) / 2
    out["tenkan"], out["kijun"] = midrange(fast), midrange(slow)
    out["cloud_a"] = ((out.tenkan+out.kijun)/2).shift(shift)
    out["cloud_b"] = midrange(long).shift(shift)
    n = cfg.get("levels", 20)
    out["support"], out["resistance"] = l.shift().rolling(n).min(), h.shift().rolling(n).max()
    n = cfg.get("trend", 20)
    out["trend"] = c / c.rolling(n).mean() - 1
    out["momentum"] = c.pct_change(cfg.get("momentum", 5))
    return out
