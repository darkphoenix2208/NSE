import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

import numpy as np
import pandas as pd
import httpx

from nifty.alerts import advance, allowed_endpoint, deliver, events
from nifty.api import app
from nifty.backtest import simulate
from nifty.job import remote
from nifty.market import Calendar, CSVProvider, IST, Store, parse
from nifty.model import experiment, features, partitions
from nifty.quant import block_means, diagnostics, quant_series
from nifty.research import build, freshness, load_calendar, with_outcomes
from nifty.technical import indicators, validate_config, wilder

NOW = datetime(2026, 11, 11, 13, tzinfo=timezone.utc)
CSV = "Index Name,Date,Open,High,Low,Close\nNIFTY 50,09 Nov 2026,100,104,98,103\n"


def fixture(size=360, flat=False):
    rng = np.random.default_rng(50)
    idx = pd.bdate_range("2024-01-01 15:30", periods=size, tz=IST)
    close = np.repeat(100., size) if flat else 100*np.exp(np.cumsum(rng.normal(0, .012, size)))
    return pd.DataFrame({"open":close-.25, "high":close+1, "low":close-1, "close":close}, index=idx)


class MarketTests(unittest.TestCase):
    def test_parse_nse_style_and_timezone(self):
        bars = parse(CSV, "1d", Calendar(), NOW)
        self.assertEqual(bars[0].ts.isoformat(), "2026-11-09T10:00:00+00:00")
        self.assertEqual(bars[0].close, 103)

    def test_invalid_instrument_bar_and_holiday(self):
        for csv in (CSV.replace("NIFTY 50","NIFTY BANK"), CSV.replace(",98,",",nan,"),
                    CSV.replace(",104,",",101,"), CSV.replace("09 Nov","14 Nov")):
            with self.subTest(csv=csv), self.assertRaises(ValueError):
                parse(csv, "1d", Calendar(), NOW)
        with self.assertRaises(ValueError):
            parse(CSV,"1d",Calendar(frozenset({date(2026,11,9)})),NOW)

    def test_malformed_csv_reports_a_validation_error(self):
        for bad in (CSV.rstrip().rsplit(",", 1)[0], CSV.rstrip() + ",extra",
                    CSV.replace("Open,High", "Open,Open")):
            with self.subTest(csv=bad), self.assertRaises(ValueError):
                parse(bad, "1d", Calendar(), NOW)

    def test_intraday_session_and_alignment(self):
        header = "timestamp,open,high,low,close\n"
        for stamp, correct in (("2026-11-09T09:20:00+05:30",True),
                               ("2026-11-09T09:17:00+05:30",False),
                               ("2026-11-09T09:15:00+05:30",False),
                               ("2026-11-09T09:20:00",False)):
            with self.subTest(stamp=stamp):
                csv = header+stamp+",100,103,100,101"
                if correct:
                    self.assertEqual(len(parse(csv,"5m",Calendar(),NOW)),1)
                else:
                    with self.assertRaises(ValueError):
                        parse(csv,"5m",Calendar(),NOW)

    def test_retries_and_since_query(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock()
        response.read.return_value = CSV.encode()
        with patch("nifty.market.urlopen",side_effect=[URLError("down"),response]) as http, patch("nifty.market.time.sleep"):
            self.assertEqual(CSVProvider("test",url="https://data.example/feed").read("1d",NOW),CSV)
            self.assertIn("since=2026",http.call_args.args[0].full_url)

    def test_incremental_cache_outage_and_signal_reproducibility(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"research.sqlite")
            feed = Mock(name="provider")
            feed.name = "test"
            feed.read.return_value = CSV
            self.assertEqual(store.ingest(feed,"1d",Calendar(),NOW),1)
            self.assertEqual(store.ingest(feed,"1d",Calendar(),NOW),0)
            self.assertIsNotNone(feed.read.call_args.args[1])
            feed.read.side_effect = URLError("unavailable")
            with self.assertRaises(URLError):
                store.ingest(feed,"1d",Calendar(),NOW)
            outputs = [build(store,Calendar(),NOW,{"1d":"URLError"}) for _ in range(2)]
            self.assertEqual(*outputs)
            self.assertEqual(len(outputs[0]["intervals"]["1d"]["history"]),1)
            self.assertEqual(outputs[0]["intervals"]["1d"]["signal"]["state"],"INSUFFICIENT EVIDENCE")
            self.assertEqual(outputs[0]["intervals"]["1d"]["status"],"stale")
            self.assertEqual(outputs[0]["intervals"]["1m"]["status"],"unavailable")
            json.dumps(outputs[0],allow_nan=False)

    def test_weekly_only_complete_period(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"test.db")
            feed = Mock()
            feed.name = "test"
            feed.read.return_value = "date,open,high,low,close\n" + "\n".join(
                f"2026-11-{day:02},100,101,99,100" for day in (2,3,4,5,6,9,10,11))
            store.ingest(feed,"1d",Calendar(),NOW)
            result = store.frame("1w",Calendar(),NOW)
            self.assertEqual(len(result),1)
            self.assertEqual(result.index[0].day,6)

    def test_holiday_freshness(self):
        calendar = Calendar(frozenset({date(2026,11,11)}),2026)
        stamp = datetime(2026,11,10,15,30,tzinfo=IST)
        self.assertEqual(freshness("1d",stamp,NOW,calendar),"historical")

    def test_bundled_nse_calendar_and_completed_close(self):
        calendar = load_calendar(None)
        self.assertEqual(calendar.coverage_year, 2026)
        self.assertFalse(calendar.session(date(2026, 1, 15)))
        self.assertFalse(calendar.session(date(2026, 12, 25)))
        self.assertTrue(calendar.session(date(2026, 12, 24)))
        close = datetime(2026, 12, 24, 15, 30, tzinfo=IST)
        weekend = datetime(2026, 12, 26, 16, tzinfo=IST)
        self.assertEqual(freshness("5m", close, weekend, calendar), "historical")
        self.assertEqual(freshness("5m", close-timedelta(minutes=5), weekend, calendar), "stale")
        next_session = datetime(2026, 12, 28, 10, tzinfo=IST)
        self.assertEqual(freshness("5m", close, next_session, calendar), "stale")
        self.assertEqual(freshness("5m", next_session-timedelta(minutes=5), next_session, calendar), "delayed")


class ResearchTests(unittest.TestCase):
    def test_wilder_seed(self):
        self.assertEqual(wilder(pd.Series([1.,2.,3.,8.]),3).iloc[2],2.)
        self.assertAlmostEqual(wilder(pd.Series([1.,2.,3.,8.]),3).iloc[3],4.)

    def test_all_indicator_groups_and_configuration(self):
        flat = fixture(100,flat=True)
        result = indicators(flat)
        expected = {"sma":100, "ema":100, "rsi":50, "macd":0, "macd_signal":0, "macd_hist":0,
                    "bb_mid":100, "bb_upper":100, "bb_lower":100, "atr":2, "adx":0, "supertrend":106,
                    "stoch_k":50, "stoch_d":50, "roc":0, "tenkan":100, "kijun":100, "cloud_a":100,
                    "cloud_b":100, "support":99, "resistance":101, "trend":0, "momentum":0}
        for key,value in expected.items():
            with self.subTest(indicator=key):
                self.assertAlmostEqual(result[key].iloc[-1],value)
        self.assertEqual(indicators(flat,{"sma":3}).sma.first_valid_index(),flat.index[2])

    def test_indicator_config_rejects_invalid_values(self):
        for config in ({"sma":0},{"rsi":True},{"macd":[30,20,9]},
                       {"bollinger":[20,0]},{"unknown":20}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                validate_config(config)

    def test_outcome_records_incorrect_signal(self):
        bars = fixture(4,flat=True)
        bars.loc[bars.index[1],"close"] = 95
        archived = {"timestamp":bars.index[0].isoformat(),"state":"PAPER BUY","model":{"probability_up":.7}}
        output = with_outcomes([archived],bars)[0]["outcome"]
        self.assertFalse(output["direction_correct"])
        self.assertAlmostEqual(output["brier_loss"],.49)
        self.assertNotIn("outcome",archived)

    def test_feature_prefix_invariance(self):
        bars = fixture()
        for fn in (indicators,quant_series):
            pd.testing.assert_frame_equal(fn(bars).iloc[:250],fn(bars.iloc[:250]))
        full = features(bars,indicators(bars),quant_series(bars))
        prefix = bars.iloc[:250]
        pd.testing.assert_frame_equal(full.iloc[:250],features(prefix,indicators(prefix),quant_series(prefix)))

    def test_quant_diagnostics(self):
        q = quant_series(fixture(140,flat=True))
        self.assertEqual(q.regime.iloc[-1],"uncertain")
        self.assertEqual(q.volatility_forecast.iloc[-1],0)
        self.assertEqual(block_means(np.ones(40)),[1,1])
        self.assertEqual(diagnostics(q)["ten_bar_return_scenarios"],[0,0,0])

    def test_training_reproducibility_and_purge(self):
        bars = fixture()
        x = features(bars,indicators(bars),quant_series(bars))
        runs = [experiment(bars,x) for _ in range(2)]
        self.assertEqual(*runs)
        self.assertIsNotNone(runs[0]["test_brier"])
        walks,train,cal,test = partitions(len(bars)-1)
        for left,right in walks + [(train,cal),(cal,test)]:
            self.assertLess(left.stop,right.start)
        self.assertIsNone(experiment(bars.iloc[:100],x.iloc[:100]).get("probability_up"))
        modified = bars.copy()
        modified.loc[bars.index[test.start+5]:,"close"] *= 2
        compare = experiment(modified,features(modified,indicators(modified),quant_series(modified)))
        self.assertEqual(runs[0]["candidate_brier"],compare["candidate_brier"])

    def test_fills_costs_and_drawdown(self):
        bars = fixture(3,flat=True)
        bars.loc[bars.index[1],"open"] = 95
        bars.loc[bars.index[2],"open"] = 105
        decision = pd.Series([True,False,False],index=bars.index)
        result = simulate(bars,decision,starting=1000)
        self.assertEqual([t["price"] for t in result["trades"]],[95,105])
        self.assertAlmostEqual(result["value"],1000/(95*1.001)*105*.999)
        self.assertEqual(result["metrics"]["win_rate"],1)
        self.assertEqual(result["metrics"]["max_drawdown"],0)


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.rule = {"id":"rule", "kind":"threshold","interval":"1d","value":100,"cooldown":60}
        self.data = {"generated_at":NOW.isoformat(),"intervals":{"1d":{"bars":[{"close":99},{"close":102}],
                      "signal":{"timestamp":NOW.isoformat()}}}}

    def test_dedup_and_cooldown_with_retry(self):
        delivery = Mock(side_effect=["retry","sent"])
        sent = advance({},self.data,[self.rule],[],{"endpoint":"fixture"},delivery,NOW)
        self.assertEqual(sent[0]["delivery"],"pending")
        again = advance({},self.data,[self.rule],sent,{"endpoint":"fixture"},delivery,NOW)
        self.assertEqual(again[0]["delivery"],"sent")
        self.assertEqual(len(again),1)
        self.assertEqual(delivery.call_count,2)
        self.assertIsNone(events(self.data,self.data,self.rule))

    def test_fallback_and_url_allowlist(self):
        result = advance({},self.data,[self.rule],[],None,Mock(),NOW)
        self.assertEqual(result[0]["delivery"],"in-app")
        self.assertTrue(allowed_endpoint("https://fcm.googleapis.com/fcm/send/example"))
        self.assertFalse(allowed_endpoint("https://fcm.googleapis.com@localhost/a"))
        self.assertFalse(allowed_endpoint("http://fcm.googleapis.com/a"))

    def test_bad_subscription_does_not_abort_scheduled_job(self):
        with patch.dict(os.environ, {"VAPID_PRIVATE_KEY": "fixture"}):
            for endpoint in (None, [], "https://[", "https://fcm.googleapis.com///"):
                self.assertFalse(allowed_endpoint(endpoint))
                self.assertEqual(deliver({"endpoint": endpoint}, {}), "failed")
            self.assertEqual(deliver({}, {}), "failed")

    def test_partial_vapid_config_keeps_in_app_notification(self):
        with patch.dict(os.environ, {"VAPID_PRIVATE_KEY": "fixture"}, clear=True):
            self.assertEqual(deliver({"endpoint": "https://fcm.googleapis.com/a"}, {}), "in-app")

    @unittest.skipUnless(importlib.util.find_spec("pywebpush"), "Web Push dependency not installed")
    def test_push_adapter_classifies_provider_responses(self):
        from pywebpush import WebPushException
        event = {"id":"test","body":"Fixture event","url":"/?interval=1d#overview","interval":"1d"}
        subscription = {"endpoint":"https://fcm.googleapis.com/fcm/send/test"}
        with patch.dict(os.environ,{"VAPID_PRIVATE_KEY":"fake","VAPID_SUBJECT":"mailto:test@example.test"}):
            with patch("pywebpush.webpush") as send:
                for status, expected in ((202,"sent"),(410,"expired"),(429,"retry"),(500,"retry"),(400,"failed")):
                    if status == 202:
                        send.side_effect = None
                    else:
                        error = WebPushException("fixture")
                        error.response = Mock(status_code=status)
                        send.side_effect = error
                    self.assertEqual(deliver(subscription,event),expected)
                self.assertEqual(send.call_args.kwargs["ttl"],1800)

    def test_alert_scans_new_bars_and_excludes_previous_observations(self):
        times = [(NOW+timedelta(minutes=i)).isoformat() for i in range(4)]
        bars = [dict(timestamp=ts,close=value,anomaly_score=score)
                for ts,value,score in zip(times,[98,105,97,98],[0,3,-4,0])]
        prior = {"intervals":{"1d":{"signal":{"timestamp":times[0]}}}}
        update = {"generated_at":times[3],"intervals":{"1d":{"signal":{"timestamp":times[3]},"bars":bars}}}
        self.assertEqual(events(prior,update,self.rule)["observation"],times[2])
        for kind, timestamp in (("percent_up",times[1]),("percent_down",times[2]),("volatility",times[2])):
            rule = dict(self.rule,kind=kind,value=2)
            self.assertEqual(events(prior,update,rule)["observation"],timestamp)
        prior["intervals"]["1d"]["signal"]["timestamp"] = times[2]
        self.assertIsNone(events(prior,update,self.rule))

    def test_provider_failure_transitions(self):
        rule = dict(self.rule,kind="failure")
        failed = dict(self.data,failures={"1d":"TimeoutError"})
        self.assertIn("#health",events({},failed,rule)["url"])
        self.assertIsNone(events(failed,failed,rule))


class WebTests(unittest.IsolatedAsyncioTestCase):
    async def test_fastapi_endpoints_and_manifest(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport,base_url="http://test") as client:
            self.assertEqual((await client.get("/api/snapshot")).json()["instrument"],"NIFTY 50")
            self.assertEqual((await client.get("/api/config")).json()["mode"],"local")
            self.assertEqual((await client.get("/api/device/test")).status_code,501)
        root = Path("web")
        manifest = json.loads((root/"manifest.webmanifest").read_text())
        self.assertEqual(manifest["display"],"standalone")
        for icon in manifest["icons"]:
            self.assertTrue((root/icon["src"].lstrip("/")).read_bytes().startswith(b"\x89PNG"))
        self.assertIn("notificationclick",(root/"sw.js").read_text())
        self.assertTrue(any(route.name == "dashboard" for route in app.routes))

    def test_publisher_identifies_itself_to_workers_dev(self):
        with patch.dict(os.environ, {"WORKER_URL": "https://research.example.workers.dev", "JOB_TOKEN": "test"}):
            with patch("nifty.job.build_opener") as build:
                build.return_value.open.return_value.__enter__.return_value.read.return_value = b"{}"
                self.assertEqual(remote("snapshot"), b"{}")
                request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), "Nifty50QuantIntelligence-Scheduler/1.1")

    def test_workflow_and_secret_boundaries(self):
        config = Path("wrangler.example.toml").read_text()
        import tomllib
        self.assertEqual(tomllib.loads(config)["assets"]["directory"],"./web")
        job = Path(".github/workflows/collect.yml").read_text()
        self.assertIn("secrets.JOB_TOKEN",job)
        self.assertIn("ENABLE_RESEARCH_JOBS",job)
        self.assertIn("timeout-minutes: 10",job)


if __name__ == "__main__":
    unittest.main()
