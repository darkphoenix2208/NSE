"""Validated NIFTY 50 data adapters. Bar timestamps represent completed observations."""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time as clock, timedelta, timezone
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
INTERVALS = ("1m", "5m", "15m", "30m", "1h", "1d", "1w", "1mo")
MINUTES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
MAX_BYTES = 8_000_000
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Calendar:
    holidays: frozenset[date] = frozenset()
    coverage_year: int | None = None

    def session(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays

    def latest_close(self, now: datetime) -> datetime:
        now = now.astimezone(IST)
        day = now.date()
        if now.time() < clock(15, 30):
            day -= timedelta(days=1)
        while not self.session(day):
            day -= timedelta(days=1)
        return datetime.combine(day, clock(15, 30), IST)


@dataclass(frozen=True)
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float


class Provider(Protocol):
    name: str

    def read(self, interval: str, since: datetime | None) -> str: ...


@dataclass(frozen=True)
class CSVProvider:
    name: str
    path: Path | None = None
    url: str | None = None

    def read(self, interval: str, since: datetime | None) -> str:
        if self.url:
            from urllib.parse import urlencode, urlsplit
            parsed = urlsplit(self.url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.fragment or parsed.username:
                raise ValueError("Feed configuration requires an HTTPS URL")
            query = {"interval": interval, "instrument": "NIFTY 50"}
            if since is not None:
                query["since"] = since.isoformat()
            url = self.url + ("&" if parsed.query else "?") + urlencode(query)
            for attempt in range(3):
                try:
                    with urlopen(Request(url, headers={"Accept": "text/csv"}), timeout=15) as response:
                        raw = response.read(MAX_BYTES + 1)
                    break
                except (URLError, TimeoutError) as error:
                    if attempt == 2 or (isinstance(error, HTTPError) and error.code not in {429, 500, 502, 503, 504}):
                        raise
                    LOG.warning("feed_retry interval=%s attempt=%s", interval, attempt + 1)
                    deadline = error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
                    if deadline and (not deadline.isdecimal() or int(deadline) > 30):
                        raise
                    time.sleep(max(2 ** attempt, int(deadline or 0)))
        elif self.path:
            with self.path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        else:
            raise ValueError("Missing feed configuration")
        if len(raw) > MAX_BYTES:
            raise ValueError("CSV exceeds size limit")
        return raw.decode("utf-8-sig")


def parse(raw: str, interval: str, calendar: Calendar, now: datetime) -> list[Bar]:
    if interval not in (*MINUTES, "1d"):
        raise ValueError("Import daily or provider-defined intraday candles")
    reader = csv.DictReader(io.StringIO(raw))
    headers = reader.fieldnames or []
    columns = {column.strip().lower(): column for column in headers}
    if len(columns) != len(headers):
        raise ValueError("CSV contains duplicate column names")
    date_key = next((columns[key] for key in ("timestamp", "date", "historicaldate") if key in columns), None)
    if date_key is None or not {"open", "high", "low", "close"}.issubset(columns):
        raise ValueError("CSV requires timestamp/date and OHLC columns")
    bars: dict[datetime, Bar] = {}
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV row {reader.line_num} has the wrong column count")
        stamp = row[date_key].strip()
        try:
            ts = datetime.fromisoformat(stamp)
        except ValueError:
            ts = datetime.strptime(stamp, "%d %b %Y")
        if interval == "1d":
            day = ts.astimezone(IST).date() if ts.tzinfo else ts.date()
            ts = datetime.combine(day, clock(15, 30), IST)
        elif ts.tzinfo is None:
            raise ValueError("Intraday timestamps must have an offset and represent the candle close")
        ts = ts.astimezone(IST)
        if not calendar.session(ts.date()) or not clock(9, 15) < ts.time() <= clock(15, 30) or ts > now:
            raise ValueError("Timestamp outside a completed regular session")
        instrument = columns.get("instrument") or columns.get("index name")
        if instrument and row[instrument].strip().upper() != "NIFTY 50":
            raise ValueError("Unexpected instrument")
        o, h, l, c = (float(row[columns[key]].replace(",", "")) for key in ("open", "high", "low", "close"))
        if not all(math.isfinite(x) and x > 0 for x in (o, h, l, c)) or not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("Invalid OHLC values")
        utc = ts.astimezone(timezone.utc)
        bar = Bar(utc, o, h, l, c)
        if interval in MINUTES:
            elapsed = (ts.hour*60 + ts.minute) - (9*60 + 15)
            if ts.second or ts.microsecond or (elapsed % MINUTES[interval] and ts.time() != clock(15, 30)):
                raise ValueError("Candle close is misaligned with the chosen interval")
        if utc in bars and bars[utc] != bar:
            raise ValueError("Conflicting candle at the same timestamp")
        bars[utc] = bar
    return sorted(bars.values(), key=lambda bar: bar.ts)


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript(Path(__file__).with_name("schema.sql").read_text())

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def ingest(self, provider: Provider, interval: str, calendar: Calendar, now: datetime) -> int:
        with closing(self.connect()) as db:
            last, = db.execute("SELECT MAX(ts) FROM bars WHERE interval=?", (interval,)).fetchone()
            since = datetime.fromisoformat(last) if last else None
            bars = parse(provider.read(interval, since), interval, calendar, now)
            with db:
                before = db.total_changes
                db.executemany("INSERT OR IGNORE INTO bars VALUES (?,?,?,?,?,?,?)",
                               [(interval, b.ts.isoformat(), b.open, b.high, b.low, b.close, provider.name)
                                for b in bars])
                return db.total_changes - before

    def frame(self, interval: str, calendar: Calendar, now: datetime) -> pd.DataFrame:
        base = "1d" if interval in {"1w", "1mo"} else interval
        with closing(self.connect()) as db:
            frame = pd.read_sql_query(
                "SELECT ts,open,high,low,close,source FROM bars WHERE interval=? AND ts<=? ORDER BY ts",
                db, params=(base, now.astimezone(timezone.utc).isoformat()))
        frame.index = pd.to_datetime(frame.pop("ts"), utc=True).dt.tz_convert(IST)
        if interval == base or frame.empty:
            return frame
        groups = frame.index.tz_localize(None).to_period("W-FRI" if interval == "1w" else "M")
        output = []
        for period, group in frame.groupby(groups):
            end = period.end_time.date()
            while not calendar.session(end):
                end -= timedelta(days=1)
            if group.index[-1].date() != end:
                continue
            expected = {d.date() for d in pd.date_range(period.start_time, period.end_time)
                        if calendar.session(d.date())}
            if set(group.index.date) != expected:
                continue
            output.append((group.index[-1], group.open.iloc[0], group.high.max(), group.low.min(),
                           group.close.iloc[-1], ", ".join(dict.fromkeys(group.source))))
        return pd.DataFrame(output, columns=["ts", "open", "high", "low", "close", "source"]).set_index("ts")

    def record(self, signal: dict) -> None:
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO signals VALUES (?,?,?,?)",
                       (signal["interval"], signal["timestamp"], signal["version"], json.dumps(signal, allow_nan=False)))

    def history(self, interval: str) -> list[dict]:
        with closing(self.connect()) as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM signals WHERE interval=? ORDER BY ts DESC, version LIMIT 100", (interval,))]
