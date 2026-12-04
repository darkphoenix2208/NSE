# NIFTY 50 data

## Source assessment, 4 December 2026

| Source | Documented coverage and access | Decision |
| --- | --- | --- |
| NSE Indices historical export | Official daily Index Name, Date and OHLC downloads. No published throughput or uptime commitment for programmatic CSV collection found. The disclaimer states that index data use or distribution requires a license. | Compatible manual import when authorized. No scraping or default public redistribution. |
| Upstox historical candle V3 | Documented authenticated market-data API with minutes/hours and daily/weekly/monthly units, instrument-dependent availability, and request window limits. Intraday history starts from January 2022 according to its usage documentation. The historical candle endpoint advertises 50 requests/second, 500/minute and 2,000/30 minutes. | Considered for authorized private use. It requires account/API authentication and has data-use restrictions. Kept outside default deployment. |
| Authorized CSV over HTTPS | Operator supplies an endpoint with its own access, latency, retention and terms. | Optional automated adapter. Provider must expressly allow the intended usage and cloud storage. |

[Official export](https://www.niftyindices.com/reports/historical-data) · [NSE Indices disclaimer](https://www.niftyindices.com/disclaimer) · [Upstox candle API](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) · [Upstox usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/)

A no-account, free, authorized NIFTY 50 feed suitable for unattended cloud collection was not verified. The repository includes no market data, index volume, placeholder provider credentials, or synthetic production bars. The CSV template below describes column names only.

```csv
instrument,timestamp,open,high,low,close
```

## Import and feed contract

- Daily timestamps normalize to 15:30 IST on the observation date. Accepted daily date encodings are ISO or `DD Mon YYYY`. Daily imports validate the regular session date.
- Provider-native intraday data uses complete bar-end timestamps with a UTC offset, regular session alignment, and a shorter terminal bar at 15:30 where applicable. Off-session, future, conflicting and malformed bars fail validation. Import the price index only.
- `FEED_URL` accepts URL-encoded `instrument=NIFTY 50`, `interval=1d` (or another selected native interval), and an optional UTC ISO-8601 `since`. Initial runs request all available history within the 8 MB response limit. Subsequent runs request from the latest stored timestamp. Up to three attempts cover transient network failures and rate limits. The feed should paginate or supply a bounded history on its own.
- SQLite deduplicates by timeframe and UTC bar timestamp. A feed failure retains the last committed bars and exposes its error class. Blank CSVs require headers. Historical corrections require an explicit cache rebuild. Cross-provider adjustment and reconciliation are outside the current implementation.
- The default calendar includes official 2026 regular-session holidays and the January 15 amendment. To override it, set `NSE_CALENDAR_JSON` or `--calendar` to an object containing `year`, `holidays` (array of official ISO dates for that year), and optionally `historical_holidays` (array of earlier official dates). Refresh annually and include historical holidays for the imported range. Regular session hours are 09:15–15:30 in Asia/Kolkata. Special weekend and shortened sessions require calendar extension. Directional signals are gated on coverage for the current year.
- A weekly or monthly bar requires the expected final session and all expected regular daily bars. Missing dates result in skipped aggregate candles. Missing native intervals remain unavailable.
- Current end-of-day bars and completed aggregates are historical. During regular trading hours, intraday bars are delayed or stale based on age. Between sessions, a complete last session is historical. Market-data latency can differ from scheduler latency. The application never claims a live feed.

[NSE schedule and holidays](https://www.nseindia.com/resources/exchange-communication-holidays)

[2026 annual holiday circular](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) · [January 15 amendment](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf)
