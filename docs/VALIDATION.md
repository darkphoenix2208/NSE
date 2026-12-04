# Validation results

Verified on 4 December 2026 in the Cloud development environment.

| Check | Result |
| --- | --- |
| Python suite with optional research and Web Push packages | 21 passed |
| Worker unit tests with a mocked KV binding | Reader and publisher authorization, rule validation, alert history, endpoint validation and rate limiting exercised |
| Real local API and Chromium | Mobile 390px and desktop 1440px smoke checks passed. Chromium reported zero installability errors in a temporary persistent profile. The offline shell, timeframe selection, two themes, chart overlays, candlestick readout and paper transactions worked. |
| Python dependency audit | `pip-audit --strict -r requirements-research.txt` reported no known vulnerabilities. |
| Data-provider and push failure tests | Mocked retries, cooldown, deduplication, expired subscriptions, in-app fallback and outage handling passed |
| Statistical and backtesting checks | Fixed-value indicator tests, feature-prefix invariance, chronological purge, fitting reproducibility, next-open fills with transaction costs and incorrect-signal outcome recording passed |

The test inputs are deterministic fixtures. These results measure software behavior. There is no genuine NIFTY 50 validation dataset in the repository and no reported out-of-sample market accuracy or simulated market profitability. Obtain an authorized historical series and run the job to produce those results. A provider integration run, production Worker runtime, GitHub scheduler run and real phone push delivery require operator provisioning.

## Reproduce

Run the test commands in the README. The Chromium check uses Playwright and a local FastAPI server. Its populated chart scenario intercepts the API with an explicitly labelled fixture.

```sh
BROWSER_URL=http://127.0.0.1:3000 python tests/browser_smoke.py
```

## Deployment-readiness follow-up
Latest result: 25 Python tests and 3 Worker unit tests passed.

- Wrangler 4.171.0 completed a deployment dry run with static assets, KV, and rate-limit bindings. It did not create any remote resources.
- A local Wrangler integration ran the scheduler twice against actual local KV. It verified private API access, SQLite restoration, snapshot updates, and a directional percentage alert in the in-app history. Test candles were fixtures.
- Added regression tests for malformed CSVs, official holiday and between-session freshness behavior, and detection of alert conditions on bars collected between runs.
- Re-ran Chromium mobile and desktop checks for the PWA and paper portfolio.

To reproduce the local Worker integration, start an isolated `wrangler dev --local` on port 3013 using the example configuration and a local-only test KV namespace ID. Set its reader and publisher secrets to distinct test values at least 32 characters long. Supply the same values through `WORKER_SMOKE_READER` and `WORKER_SMOKE_PUBLISHER` and run `python -m tests.worker_smoke`. The test writes fixtures. Use fresh isolated Wrangler state.
