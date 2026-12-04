# Zero recurring cost deployment

This deployment uses a private GitHub repository on GitHub Free and a Cloudflare Workers Free project on its provided HTTPS hostname. Keep both accounts within free allowances. Do not add a paid plan, domain, or paid Worker feature. Verify that an applicable GitHub Actions spending control stops usage at a zero paid budget, or keep the account without a payment method for overages. Other repositories can draw from the same account allowance.

## Set up

1. Create a private repository and push this project. The default branch must contain both workflows. Configure an Actions budget with **Stop usage when budget limit is reached** and a paid budget of zero, where your account supports it. Keep `ENABLE_RESEARCH_JOBS` unset until the remaining setup is ready.
2. In Cloudflare, create a Free Workers project and private Workers KV namespace. Copy `wrangler.example.toml` to `wrangler.toml` and set the namespace ID. Authenticate Wrangler (version 4.36 or later) using your own account and run `npx wrangler@4 deploy`. Wrangler may deploy the initial public app shell before secrets are set. Private API requests fail closed until secrets exist.
3. Generate two independent random keys, each with at least 32 random bytes, for example with `openssl rand -hex 32`. Set `RESEARCH_TOKEN` and `JOB_TOKEN` as Worker secrets using separate `npx wrangler@4 secret put NAME` prompts. Copy the job key to a GitHub Actions secret named `JOB_TOKEN`. The research key is entered in the dashboard.
4. In GitHub Actions variables, set `WORKER_URL` to the deployed HTTPS origin and optionally override the bundled 2026 calendar with `NSE_CALENDAR_JSON`. Replace it each year using official regular-session notices. Set the optional `FEED_URL` secret and `FEED_INTERVALS` variable only with an authorized compatible feed. `INDICATORS_JSON` optionally overrides indicator settings. Use the [push guide](MOBILE.md) for VAPID settings.
5. Enable the scheduler with repository variable `ENABLE_RESEARCH_JOBS=true`. Dispatch **Scheduled private research** once. Verify the Worker snapshot and Health view. The scheduled publisher sends an app-specific User-Agent, which Cloudflare recommends for automated clients on [workers.dev](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/). An empty or stale snapshot is expected without current authorized data. Provider errors are visible on Health and in the run logs.
6. To seed authorized historical data into your private deployment, run the following once from a trusted runtime with `WORKER_URL` and `JOB_TOKEN` supplied through its secret store. Pause scheduled publishing during manual cache writes. GitHub actions continues on its own after deployment.

```sh
python -m nifty.job --cloud --csv data/nifty50.csv --interval 1d --calendar data/calendar.json
```

## Quota and latency estimate

| Resource | Planned workload | Free-tier comparison |
| --- | --- | --- |
| GitHub Linux runner | At most 46 scheduled runs in a 31-day month. At the 10-minute timeout, about 460 Linux minutes. 20 eight-minute CI runs add up to 160, for an estimated ceiling of 620 plus manual runs. | Confirm your account's included private Actions allowance and current minute pricing before enabling. With the documented example Linux rate of US$0.006/min, 620 minutes correspond to US$3.72 of metered compute before plan allowance. |
| Worker requests | At most 3 API calls per dashboard refresh. Eight devices open continuously, refreshing once per five minutes, would use about 6,912 requests/day, plus under 40 routine job calls. | 100,000 Worker requests/day on Free. Static asset requests have a separate free serving path. Worker CPU limits can still reject large operations. |
| KV reads and writes | At most 3 dashboard key reads per refresh plus fewer than 100 routine job reads/day. Up to 20 job writes/day with eight devices, plus settings edits. | 100,000 reads/day and 1,000 writes/day. KV is eventually consistent and caps writes to the same key at one per second. |
| Persistent storage | Two capped 24 MiB values and small per-device entries, under 50 MiB total. No market data published as a GitHub artifact. | KV Free includes 1 GB storage, with a 25 MiB value cap. Configure cache export and retention before sustained minute-level ingestion. |
| Web Push | At most three send attempts per device per job. Each event also appears in app history. | Uses browser-operated push services. Delivery depends on browser/OS policy and endpoint limits. |

The schedule is 15:47 and 17:47 IST Monday–Friday. For a 15:30 close, the first target is 17 minutes after close plus provider, scheduler and push delay. If the provider publishes between the two targets, the second target is 2 hours 17 minutes after close plus overhead. Missed jobs or unavailable data can delay an alert until a later session. The alert scan evaluates newly collected bars within the latest 800 observations and reports the latest match per rule. A crossing can go undetected if it happens between recorded closes or outside the retained alert window. This is an end-of-day research schedule even if the feed supplies minute candles. GitHub scheduling is best effort and jobs may be delayed or dropped. Holidays may still trigger the inexpensive job, but new data must pass the configured calendar checks.

The deployment has an expected recurring infrastructure cost of ₹0 within those limits with overages disabled. This estimate assumes provisioned Free accounts, an authorized zero-cost source, standard runners and workers, and no paid custom domain.

[GitHub usage allowances](https://docs.github.com/en/billing/reference/product-usage-included) · [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [GitHub spending controls](https://docs.github.com/en/billing/how-tos/set-up-budgets) · [Scheduled event behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) · [Workers asset limits](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) · [KV limits](https://developers.cloudflare.com/kv/platform/limits/)

## Operate

Monitor Actions duration and account quota. Disable collection by removing or changing `ENABLE_RESEARCH_JOBS`. Keep data and private keys in their respective secret stores. Rotate the reader and job keys independently. Back up the SQLite cache privately if the source license permits it. Never publish snapshots or logs containing raw licensed bars or subscription endpoints.
