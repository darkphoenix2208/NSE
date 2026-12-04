"""Integration test for an isolated, local Wrangler Worker and its KV bindings.

This script writes fixture data. Keep the URL on a dedicated loopback test Worker.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from nifty import job

BASE = os.environ.get("WORKER_SMOKE_URL", "http://localhost:3013")
assert urlsplit(BASE).hostname in {"localhost", "127.0.0.1", "::1"}
READER = os.environ["WORKER_SMOKE_READER"]
PUBLISHER = os.environ["WORKER_SMOKE_PUBLISHER"]
DEVICE = "d" * 32
RULE = {"id": "a"*32, "kind": "percent_up", "interval": "1d", "value": 2, "cooldown": 5}


def request(path, token=None, data=None, missing=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with urlopen(Request(BASE + path, headers=headers, data=data,
                             method="PUT" if data is not None else "GET"), timeout=10) as response:
            return response.read()
    except HTTPError as error:
        if error.code == 404 and missing is not None:
            return missing
        print(f"Request failed: {error.code} {path}", file=sys.stderr)
        raise


def local_remote(path, *, data=None, missing=None):
    return request("/internal/"+path, PUBLISHER, data, missing)


def run_job(directory, csv_file, day):
    db = directory/"cache.sqlite"
    if db.exists():
        db.unlink()
    output = directory/"snapshot.json"
    with patch.object(job, "remote", local_remote), patch.object(job, "datetime") as clock:
        clock.now.return_value = datetime(2026, 12, day, 12, 17, tzinfo=timezone.utc)
        argv = ["nifty.job", "--cloud", "--csv", str(csv_file), "--db", str(db),
                "--output", str(output), "--no-train"]
        with patch.object(sys, "argv", argv):
            job.main()


assert b"Quant Intelligence" in request("/")
try:
    request("/api/snapshot")
except HTTPError as error:
    assert error.code == 401
else:
    raise AssertionError("Anonymous user could read a private snapshot")
assert json.loads(request("/api/config", READER))["mode"] == "cloud"
request("/api/device/"+DEVICE, READER, job.encode({"rules":[RULE], "subscription": None}))

with TemporaryDirectory() as folder:
    directory = Path(folder)
    csv_file = directory/"fixture.csv"
    csv_file.write_text("date,open,high,low,close\n2026-12-02,100,101,99,100\n")
    run_job(directory, csv_file, 2)
    csv_file.write_text("date,open,high,low,close\n2026-12-03,102,106,101,105\n")
    run_job(directory, csv_file, 3)

snapshot = json.loads(request("/api/snapshot", READER))
assert snapshot["intervals"]["1d"]["sample_size"] == 2
assert snapshot["intervals"]["1d"]["bars"][-1]["close"] == 105
history = json.loads(request("/api/device/"+DEVICE, READER))["history"]
assert len(history) == 1 and history[0]["delivery"] == "in-app"
assert history[0]["observation"].startswith("2026-12-03")
assert request("/internal/cache", PUBLISHER).startswith(b"SQLite format 3\0")
print("Local Wrangler integration passed: reader auth, private KV publish/read, SQLite restore and alert history.")
