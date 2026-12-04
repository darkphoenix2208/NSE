# Research methodology

## Indicators and statistics

Causal completed-bar indicators live in [technical.py](../nifty/technical.py). Indicator settings are independent:

| Setting | Default |
| --- | --- |
| `sma`, `ema` | 20, 20 |
| `rsi`, `atr`, `adx` | 14, 14, 14 |
| `macd` | [12, 26, 9] |
| `bollinger` | [20, 2] |
| `supertrend` | [10, 3] |
| `stochastic` | [14, 3] |
| `roc` | 12 |
| `ichimoku` | [9, 26, 52, 26] |
| `levels`, `trend`, `momentum` | 20, 20, 5 |

Wilder smoothing uses an SMA seed. Bollinger Bands use the population window variance. Ichimoku cloud lines are shifted forward on the index so only information previously available at a chart timestamp enters the features. Support and resistance exclude the current bar.

Quantitative outputs include lagged-return dependence, rolling momentum and z-score, mean reversion, EWMA volatility, rolling lag-one autocorrelation, outlier scoring against past returns, and a standardized rolling mean-shift score. Regime labels use net-move efficiency and relative volatility and are descriptive heuristics. Diagnostics include empirical distribution quantiles, regime-conditioned next returns, block-resampled ten-bar return scenarios and block intervals for average returns. These intervals assume the sampled dependence pattern is representative. Regime thresholds and the change-point score have no established NIFTY predictive significance. Formal multiple-testing corrections and formal changepoint calibration are future work.

## Direction models

The target is whether the next completed close exceeds the current close. At least 320 bars and class diversity are required. Features use only completed candles and are tested for prefix invariance. Candidate selection uses expanding walk-forward folds in approximately the first 65% of observations. A separate ~13% chronological segment fits sigmoid calibration. The final ~18% is held out, with gaps at boundaries. The last bar has no known target and is used only for inference.

Candidates include the base-rate and simple momentum baselines, autoregressive logistic direction, multivariate logistic regression, a shallow random forest, and a probability-average ensemble. The optional research extras include CPU XGBoost, LightGBM, and a Gaussian two-state HMM using a forward-only filter. Seed and input data contribute to a per-run version. Classifier coefficients or tree importances are descriptive. The latest bars influence inference and dataset versioning. They never enter earlier training and calibration splits. The scheduled job reuses unchanged model outputs when model configuration and the input dataset are unchanged.

A model estimate is admitted only when a paired moving-block interval for the reserved sample Brier improvement clears zero against the base rate and, for advanced candidates, the momentum comparator. These are within-run evidence gates. Repeating the experiment on overlapping rolling samples reuses information, and the experiment does not establish generalization or profitability. Reported metrics include Brier score, accuracy, precision, recall, and a calibration-to-test mean probability shift as a drift proxy. The signal engine requires calendar coverage, fresh evidence, confidence and agreement. Different bar sizes can disagree. A neural network is deferred until licensed history and an experimental compute budget support it.

## Backtests and paper portfolio

Rules are fixed before evaluation. The last approximately 18% of bars are compared for a long/flat trend rule, a z-score mean reversion rule, passive index exposure and cash. A completed close produces the next open decision. Each side incurs a combined 10 bps transaction cost and slippage assumption. The account is marked to sampled closes. The final open position is marked without forced liquidation. Sharpe and Sortino use a zero cash-rate assumption and approximate bars per year. Annualized growth uses elapsed calendar days and requires at least one month. Undefined ratios are missing. Regime summaries assign the prior known regime. An in-sample strategy optimizer is absent.

The index is an abstract exposure. Simulation omits dividends, tracking error, taxes, lot constraints, liquidity, futures basis, and detailed executable spread. These metrics cannot support a claim about trading a real NIFTY instrument. The frontend's manual paper fills use the displayed historical close. Archived signal replay uses the next available open within the displayed snapshot. Both use fictional capital and apply 10 bps per simulated side.
