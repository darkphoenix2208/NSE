"""Local import or one cloud update, invoked by an external scheduler."""
import argparse
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .alerts import advance, deliver
from .market import CSVProvider, INTERVALS, Store
from .research import build, load_calendar

LOG = logging.getLogger(__name__)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def remote(path, *, data=None, missing=None):
    base = os.environ["WORKER_URL"].rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("WORKER_URL requires HTTPS")
    request = Request(base + "/internal/" + path, data=data,
                      headers={"Authorization": "Bearer " + os.environ["JOB_TOKEN"],
                               "User-Agent": "Nifty50QuantIntelligence-Scheduler/1.1"},
                      method="PUT" if data is not None else "GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=40) as reply:
            return reply.read(25 * 1024**2 + 1)
    except HTTPError as exc:
        if exc.code == 404 and missing is not None:
            return missing
        raise


def encode(blob):
    return json.dumps(blob, separators=(",", ":"), allow_nan=False).encode()


def main():
    config = argparse.ArgumentParser()
    config.add_argument("--db", type=Path, default=Path("data/research.sqlite"))
    config.add_argument("--output", type=Path, default=Path("data/snapshot.json"))
    config.add_argument("--csv", type=Path)
    config.add_argument("--interval", choices=INTERVALS[:-2], default="1d")
    config.add_argument("--calendar", type=Path)
    config.add_argument("--indicators", type=Path)
    config.add_argument("--no-train", action="store_true")
    config.add_argument("--cloud", action="store_true")
    args = config.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.db.parent.mkdir(parents=True, exist_ok=True)
    if args.cloud:
        raw = remote("cache", missing=b"")
        if raw:
            if not raw.startswith(b"SQLite format 3\x00") or len(raw) > 24 * 1024**2:
                raise ValueError("Invalid cloud cache")
            args.db.write_bytes(raw)
        previous = json.loads(remote("snapshot", missing=b"{}"))
    else:
        previous = json.loads(args.output.read_bytes()) if args.output.exists() else {}
    store = Store(args.db)
    calendar = load_calendar(args.calendar)
    now = datetime.now(timezone.utc)
    failures = {}
    if args.csv:
        store.ingest(CSVProvider("Authorized CSV import", path=args.csv), args.interval, calendar, now)
    feed = os.environ.get("FEED_URL")
    if feed:
        intervals = os.environ.get("FEED_INTERVALS", "1d").split(",")
        for interval in intervals:
            if interval not in INTERVALS[:-2]:
                raise ValueError("Invalid feed interval configuration")
            try:
                count = store.ingest(CSVProvider("Configured authorized feed", url=feed), interval, calendar, now)
                LOG.info("collection_success interval=%s new_bars=%s", interval, count)
            except (OSError, ValueError, KeyError, TypeError) as error:
                failures[interval] = type(error).__name__
                LOG.warning("collection_failed interval=%s error_type=%s", interval, type(error).__name__)
    indicator_config = json.loads(args.indicators.read_text()) if args.indicators else None
    snapshot = build(store, calendar, now, failures, not args.no_train, previous, indicator_config)
    content = encode(snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix(".tmp")
    temp.write_bytes(content)
    temp.replace(args.output)
    if args.cloud:
        cache = args.db.read_bytes()
        if max(len(content), len(cache)) > 24 * 1024**2:
            raise ValueError("Cloud state limit reached. Export and compact before publishing.")
        remote("cache", data=cache)
        devices = json.loads(remote("devices"))
        for device in devices:
            old = device["history"]
            history = advance(previous, snapshot, device["rules"], old, device["subscription"], deliver, now)
            if history != old:
                remote("events/" + device["id"], data=encode(history))
        remote("snapshot", data=content)
    LOG.info("snapshot_written intervals=%s failures=%s", sum(bool(x["bars"]) for x in snapshot["intervals"].values()),
             len(failures))


if __name__ == "__main__":
    main()
