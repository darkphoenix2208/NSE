"""Local preview API. Bind to localhost for private CSV data."""
from pathlib import Path
import json
import os

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from .market import INTERVALS

app = FastAPI(title="NIFTY 50 Quant Intelligence", version="1.0.0")
snapshot = Path(os.environ.get("SNAPSHOT_PATH", "data/snapshot.json"))


@app.get("/api/snapshot")
async def get_snapshot():
    if snapshot.exists():
        return json.loads(snapshot.read_text())
    return {"instrument": "NIFTY 50", "generated_at": None, "failures": {},
            "intervals": {interval: {"status": "unavailable", "bars": []} for interval in INTERVALS}}


@app.get("/api/config")
async def config():
    return {"mode": "local", "vapidPublicKey": None}


@app.get("/api/device/{device}")
async def local_device(device: str):
    raise HTTPException(501, "Hosted alert rules require the Cloudflare Worker and scheduled job.")


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "web", html=True), name="dashboard")
