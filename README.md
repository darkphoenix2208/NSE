# NIFTY 50 Quant Intelligence

Private market research for the NIFTY 50 price index. The app analyzes completed candles, records simulated signals and their subsequent outcomes, and supports scheduled browser notifications and a fictional portfolio.

**Current operating mode:** Import authorized CSV history locally, or deploy the private scheduled stack with a feed you have permission to use. The app starts empty. Model metrics and backtests appear only after ingesting data. See [validation results](docs/VALIDATION.md).

## Run locally

Use Python 3.12 in an isolated environment.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m nifty.job
python -m uvicorn nifty.api:app --host 127.0.0.1 --port 3000
```

Open <http://127.0.0.1:3000>. The local server has no account system and is intended for loopback. Use the authenticated Cloudflare deployment for mobile access that outlasts a development session.

Import authorized historical data with:

```sh
python -m nifty.job --interval 1d --csv data/nifty50.csv --calendar data/calendar.json
```

The CSV accepts `date,open,high,low,close` or `timestamp,open,high,low,close`. An optional instrument column must identify NIFTY 50. Intraday times require an explicit offset and end-of-bar timestamps. Import `1m`, `5m`, `15m`, `30m`, `1h` and `1d` separately as supported by the data provider. Weekly and monthly bars come from complete daily periods. [Data contract and source research](docs/DATA.md).

## Verify

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m unittest discover -s tests -v
node --test tests/worker.test.mjs
pip-audit --strict
```

Install `requirements-research.txt` to include CPU XGBoost on Linux x86-64, LightGBM, and the two-state HMM. The default job fits the base models to keep scheduled execution small. See [model and backtest methodology](docs/RESEARCH.md).

## Deploy and install

- [Cloud deployment, free-tier usage and secrets](docs/DEPLOYMENT.md)
- [Mobile installation and notifications](docs/MOBILE.md)
- [Architecture, API and persistence](docs/ARCHITECTURE.md)
- [Implementation status and roadmap](docs/PROGRESS.md)

The default schedule requests two weekday checks after the market closes. Actual latency depends on provider publication, GitHub queueing, the job, and the browser's push service. The simulator has no order routing, account funding, or broker integration.
