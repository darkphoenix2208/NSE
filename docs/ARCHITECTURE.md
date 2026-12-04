# Architecture

```mermaid
flowchart LR
  Provider["Authorized CSV or HTTPS feed"] --> Job["Python scheduled job on GitHub Actions"]
  Calendar["NSE regular-session holiday calendar"] --> Job
  Job --> Engine["Indicators, statistics, walk-forward models and event-driven simulations"]
  Engine --> DB["SQLite candles and archived paper signals"]
  Job <--> Worker["Authenticated Cloudflare Worker"]
  Worker <--> KV["Private KV cache, snapshots, rules and event history"]
  Worker --> PWA["Mobile PWA and device-local paper portfolio"]
  Job --> Push["Standard browser push service"]
  Push --> SW["PWA service worker"]
```

Locally, FastAPI serves static assets and a JSON snapshot built by the same Python job. Hosted deployment moves Python compute to standard scheduled GitHub runners and uses the Worker for static assets and small authenticated IO requests. Private analysis, SQLite and subscriptions sit in KV. The shell may be publicly fetched. Secrets and user-owned data stay out of Git. No Redis, hosted database server or continuous Python process is needed.

## Persistence

- [SQLite schema](../nifty/schema.sql) keys candles by interval and timestamp. Signal identity combines engine, data/configuration and model versions, state and freshness. The job retains both directional and abstaining signals. The snapshot shows up to 100 versions per timeframe and adds the next observed close outcome when available.
- KV holds `cache` (SQLite bytes), `snapshot` (JSON), `device:<random-id>` (rules and optional browser subscription), and `events:<random-id>` (up to 100 deliveries). A device ID lives in local storage. Eight active configurations are supported. A single operator access key protects the dashboard deployment. A separate publisher key protects internal APIs.
- The portfolio lives in the browser's storage and uses observed index marks. Clearing site storage resets it. Scheduled execution and transient KV replication are eventually consistent. A job interruption can leave cache and snapshot versions different until the next run. Push retries can repeat a transport delivery when acknowledgement is lost. Notification tags are derived from event identity to collapse repeated display.

## API

| Method and route | Purpose | Access |
| --- | --- | --- |
| `GET /api/config` | Local/cloud mode and public VAPID key | Reader in cloud |
| `GET /api/snapshot` | Per-interval bars, signals, health, diagnostics and validation | Reader in cloud |
| `GET /api/device/{id}` | Rules, push status and recent alert history | Reader |
| `PUT /api/device/{id}` | Replace up to 16 rules and the browser subscription | Reader |
| `GET /internal/devices` | Device configuration and prior deliveries for the scheduler | Publisher |
| `GET/PUT /internal/cache` | Incremental SQLite cache | Publisher |
| `GET/PUT /internal/snapshot` | Private research snapshot | Publisher |
| `GET/PUT /internal/events/{id}` | Recent per-device delivery state | Publisher |

Cloud API requests use `Authorization: Bearer …` over HTTPS. Local FastAPI exposes OpenAPI at `/docs`. Cloud errors return a JSON `detail` field with a corresponding HTTP status. The service worker only caches static assets. A Worker rate-limit binding applies per IP. The scheduler restricts Web Push destinations to supported browser push hosts. Read credentials are single-owner access and may access any device whose ID is known. This architecture is intended for personal use.
