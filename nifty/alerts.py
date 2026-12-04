"""Pure alert evaluation and bounded push retries for scheduled jobs."""
import hashlib
import json
from datetime import datetime
from urllib.parse import urlsplit

PUSH_HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com",
              "web.push.apple.com", "notify.windows.com"}


def allowed_endpoint(endpoint):
    url = urlsplit(endpoint)
    return (url.scheme == "https" and url.hostname in PUSH_HOSTS and url.netloc == url.hostname
            and len(endpoint) <= 2048 and bool(url.path.strip("/")) and not url.fragment)


def events(old, new, rule):
    interval = rule["interval"]
    before = old.get("intervals", {}).get(interval, {})
    after = new.get("intervals", {}).get(interval, {})
    a, b = before.get("signal", {}), after.get("signal", {})
    kind, threshold = rule["kind"], rule.get("value") or 0
    closes = [bar["close"] for bar in after.get("bars", [])]
    msg = None
    same = a.get("timestamp") == b.get("timestamp")
    if kind == "threshold" and len(closes) >= 2 and not same:
        if (closes[-2] < threshold <= closes[-1]) or (closes[-2] > threshold >= closes[-1]):
            msg = f"Index crossed {threshold:g} points."
    elif kind == "percent" and len(closes) >= 2 and not same:
        move = 100*(closes[-1]/closes[-2]-1)
        if abs(move) >= threshold:
            msg = f"Index moved {move:+.2f}% in one bar."
    elif kind == "volatility" and b and not same:
        score = b["quantitative"].get("anomaly_score")
        if score is not None and abs(score) >= threshold:
            msg = f"Bar return anomaly score {score:+.2f}."
    elif kind == "signal" and b and b["state"] != a.get("state") and b["state"] != "INSUFFICIENT EVIDENCE":
        msg = b["state"]
    elif kind in {"trend", "regime"} and a and b:
        if kind == "regime":
            prev, current = a["quantitative"]["regime"], b["quantitative"]["regime"]
        else:
            def direction(signal):
                trend = signal["technical"].get("trend")
                return None if trend is None else "up" if trend > 0 else "down" if trend < 0 else "flat"
            prev, current = direction(a), direction(b)
        if current is not None and prev is not None and prev != current:
            msg = f"{kind.title()} changed from {prev} to {current}."
    elif kind == "failure" and interval in new.get("failures", {}) and interval not in old.get("failures", {}):
        msg = "Market data provider failed. Check system health."
    elif kind == "stale" and after.get("status") == "stale" and before.get("status") != "stale":
        msg = "The cached market observation is stale."
    if not msg:
        return None
    timestamp = new["generated_at"]
    identity = b.get("timestamp") if kind in {"threshold", "percent", "volatility", "signal", "trend", "regime"} else old.get("generated_at")
    key = [rule["id"], interval, identity, msg]
    return {"id": hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24],
            "rule": rule["id"], "body": msg, "time": timestamp, "interval": interval,
            "url": f"/?interval={interval}#{'health' if kind in {'failure', 'stale'} else 'overview'}",
            "attempts": 0, "delivery": "pending"}


def advance(old, snapshot, rules, history, subscription, send, now: datetime):
    history = [dict(event) for event in history]
    known = {event["id"] for event in history}
    for rule in rules:
        event = events(old, snapshot, rule)
        if event is None or event["id"] in known:
            continue
        if any(row["rule"] == rule["id"] and
               (now-datetime.fromisoformat(row["time"])).total_seconds() < rule["cooldown"]*60 for row in history):
            continue
        history.insert(0, event)
        known.add(event["id"])
    budget = 3
    for event in history[:100]:
        if event["delivery"] != "pending":
            continue
        if not subscription:
            event["delivery"] = "in-app"
            continue
        if event["attempts"] >= 3:
            event["delivery"] = "failed"
            continue
        if not budget:
            break
        budget -= 1
        try:
            result = send(subscription, event)
        except (TimeoutError, OSError):
            result = "retry"
        event["attempts"] += 1
        if result in {"sent", "expired", "in-app", "failed"}:
            event["delivery"] = result
        elif event["attempts"] >= 3:
            event["delivery"] = "failed"
    return history[:100]


def deliver(subscription, event):
    import os
    if not os.environ.get("VAPID_PRIVATE_KEY"):
        return "in-app"
    if not allowed_endpoint(subscription["endpoint"]):
        return "failed"
    from pywebpush import WebPushException, webpush
    from requests import Session

    class DirectPushSession(Session):
        def request(self, method, url, **kwargs):
            kwargs["allow_redirects"] = False
            return super().request(method, url, **kwargs)
    payload = {name: event[name] for name in ("id", "body", "url")}
    payload["title"] = f"NIFTY 50 · {event['interval']} · Research"
    try:
        with DirectPushSession() as session:
            webpush(subscription_info=subscription, data=json.dumps(payload),
                    vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                    vapid_claims={"sub": os.environ["VAPID_SUBJECT"]}, timeout=10, ttl=1800,
                    requests_session=session)
    except WebPushException as error:
        status = getattr(error.response, "status_code", None)
        if status in (404, 410):
            return "expired"
        return "retry" if status is None or status == 429 or status >= 500 else "failed"
    return "sent"
