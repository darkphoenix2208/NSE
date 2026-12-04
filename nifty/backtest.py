"""Long/flat index-point simulation. Close decisions fill at the next open."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .quant import block_means

PER_YEAR = {"1d": 252, "1w": 52, "1mo": 12, "1m": 94500, "5m": 18900,
            "15m": 6300, "30m": 3276, "1h": 1764}


def simulate(bars: pd.DataFrame, decisions: pd.Series, starting=100_000., cost_bps=10.,
             beginning=0, regimes=None, interval="1d") -> dict:
    if not len(bars) or not 0 <= beginning < len(bars):
        return {}
    if not 0 < starting or not 0 <= cost_bps < 10000:
        raise ValueError("Invalid simulation capital or costs")
    cash, units, entry = float(starting), 0., 0.
    trades, equity, returns, predicted, observed, outcomes = [], [], [], [], [], []
    fee = cost_bps / 10_000
    for i in range(beginning, len(bars)):
        bar = bars.iloc[i]
        want = bool(decisions.iloc[i-1]) if i else False
        if i and want and not units:
            entry = cash
            units = cash / (bar.open * (1+fee))
            cash = 0.
            trades.append({"timestamp": bars.index[i].isoformat(), "side": "PAPER BUY", "price": float(bar.open),
                           "units": float(units), "cost": float(units * bar.open * fee)})
        elif i and units and not want:
            cash = units * bar.open * (1-fee)
            outcomes.append(cash-entry)
            trades.append({"timestamp": bars.index[i].isoformat(), "side": "PAPER SELL", "price": float(bar.open),
                           "units": float(units), "cost": float(units * bar.open * fee)})
            units = 0.
        value = cash + units * bar.close
        change = value/(equity[-1]["value"] if equity else starting)-1
        regime = str(regimes.iloc[i-1]) if i and regimes is not None else "uncertain"
        equity.append({"timestamp": bars.index[i].isoformat(), "value": float(value)})
        returns.append((float(change), regime))
        if i:
            predicted.append(want)
            observed.append(bar.close > bars.close.iloc[i-1])
    r = np.asarray([x for x, _ in returns])
    values = np.asarray([starting] + [p["value"] for p in equity])
    risk = r.std(ddof=1) if len(r) > 1 else 0
    downside = np.sqrt(np.mean(np.minimum(r, 0)**2))
    periods = PER_YEAR[interval]
    losses = -sum(min(x, 0) for x in outcomes)
    tp = sum(p and y for p, y in zip(predicted, observed))
    both = len(observed)
    unique = sorted({regime for _, regime in returns})
    years = (bars.index[-1] - bars.index[beginning]).total_seconds()/(365.2425*86400)
    annualized = np.expm1(np.log(values[-1]/starting)/years) if years >= 1/12 else None
    return {
        "metrics": {
            "total_return": float(values[-1]/starting-1),
            "annualized_return": float(annualized) if annualized is not None and np.isfinite(annualized) else None,
            "sharpe": float(r.mean()/risk*np.sqrt(periods)) if risk else None,
            "sortino": float(r.mean()/downside*np.sqrt(periods)) if downside else None,
            "max_drawdown": float(np.min(values/np.maximum.accumulate(values)-1)),
            "profit_factor": float(sum(max(x, 0) for x in outcomes)/losses) if losses else None,
            "win_rate": float(sum(x > 0 for x in outcomes)/len(outcomes)) if outcomes else None,
            "accuracy": float(sum(p == y for p, y in zip(predicted, observed))/both) if both else None,
            "precision": float(tp/sum(predicted)) if any(predicted) else None,
            "recall": float(tp/sum(observed)) if any(observed) else None,
            "mean_bar_return_interval": block_means(r),
            "by_regime": {regime: {"bars": sum(z == regime for _, z in returns),
                                    "mean_bar_return": float(np.mean([x for x, z in returns if z == regime]))}
                          for regime in unique},
        }, "cash": float(cash), "index_units": float(units), "value": float(values[-1]), "trades": trades,
        "equity": equity, "cost_bps_per_side": cost_bps,
    }
