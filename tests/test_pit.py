"""python -m unittest discover tests      No network needed."""
import json
import random
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pit import data, engine  # noqa: E402
from pit.desk import Desk  # noqa: E402
from pit.terminal import payload  # noqa: E402

CFG = json.loads((ROOT / "config.json").read_text())["strategy"]


def market(seed, days=400, drift=0.001, first=date(2025, 1, 1)):
    rng, price, rows = random.Random(seed), 100.0, []
    for i in range(days):
        start = price * (1 + rng.gauss(0, 0.004))
        price = start * (1 + rng.gauss(drift, 0.015))
        rows.append([(first + timedelta(i)).isoformat(), start, max(start, price) * 1.004, min(start, price) * 0.996, price, 1000])
    return rows


BARS = {"AAA": market(1), "BBB": market(2, drift=0.002), "CCC": market(3, drift=-0.001)}
DAYS = [b[0] for b in BARS["AAA"]]


class Engine(unittest.TestCase):
    def test_no_look_ahead(self):
        """Changing the future must not change the past."""
        cut = 300
        other = {s: rows[:cut] + market(9, 100, first=date.fromisoformat(DAYS[cut])) for s, rows in BARS.items()}
        a, b = engine.run(BARS, CFG, DAYS), engine.run(other, CFG, DAYS)
        self.assertEqual(a["curve"][:cut], b["curve"][:cut])
        self.assertNotEqual(a["curve"][cut + 5], b["curve"][cut + 5])

    def test_fill_uses_next_open(self):
        r = engine.run(BARS, CFG, DAYS)
        opens = {s: {b[0]: b[1] for b in rows} for s, rows in BARS.items()}
        self.assertTrue(r["fills"])
        for f in r["fills"]:
            self.assertEqual(f["price"], opens[f["symbol"]][f["day"]])

    def test_books_balance(self):
        """Starting money plus every profit, minus interest, is the final equity."""
        r = engine.run(BARS, CFG, DAYS, capital=10000)
        total = 10000 + sum(t["profit"] for t in r["trades"]) + sum(p["profit"] for p in r["positions"].values())
        self.assertAlmostEqual(total - r["interest"], r["equity"], places=4)

    def test_no_borrowing_by_default(self):
        for target in (engine.run(BARS, CFG, DAYS[:n])["plan"] for n in range(100, 400, 25)):
            self.assertLessEqual(sum(target.values()), CFG["max_leverage"] + 1e-9)

    def test_costs_hurt(self):
        free = engine.run(BARS, dict(CFG, cost=0), DAYS)["equity"]
        self.assertGreater(free, engine.run(BARS, CFG, DAYS)["equity"])

    def test_block_and_stop(self):
        block = [{"from": DAYS[200], "action": "block", "symbol": "BBB"}]
        r = engine.run(BARS, CFG, DAYS, rules=block)
        self.assertNotIn("BBB", r["positions"])
        self.assertFalse([f for f in r["fills"] if f["symbol"] == "BBB" and f["day"] >= DAYS[200] and f["qty"] > 0])
        stop = [{"from": DAYS[200], "action": "stop"}]
        r = engine.run(BARS, CFG, DAYS, rules=stop)
        self.assertFalse(r["positions"])
        self.assertAlmostEqual(r["curve"][-1][1], r["curve"][200][1])
        again = stop + [{"from": DAYS[250], "action": "resume"}]
        self.assertTrue([f for f in engine.run(BARS, CFG, DAYS, rules=again)["fills"] if f["day"] >= DAYS[250]])

    def test_drawdown_guard(self):
        crash = {"AAA": BARS["AAA"][:200] + [[d, 20, 21, 19, 20, 1] for d in DAYS[200:]]}
        cfg = dict(CFG, max_drawdown=0.3, risk_per_asset=1.0)
        day = next(i for i in range(120, 200) if engine.run(crash, cfg, DAYS[:i])["positions"])
        crash = {"AAA": BARS["AAA"][:day] + [[d, 20, 21, 19, 20, 1] for d in DAYS[day:]]}
        r = engine.run(crash, cfg, DAYS)
        self.assertTrue(r["guard"])
        self.assertFalse(r["positions"])

    def test_open_session_gives_no_signal(self):
        a = engine.run(BARS, CFG, DAYS[:300], forming=DAYS[299])
        b = engine.run(BARS, CFG, DAYS[:299])
        self.assertEqual(a["weights"], b["weights"])


class Prices(unittest.TestCase):
    NOW = 1797973200  # 2026-12-22 16:00 New York

    def result(self, close, high=None, low=None):
        return {"meta": {"gmtoffset": -18000, "regularMarketTime": self.NOW, "regularMarketPrice": 137.85,
                         "regularMarketDayHigh": 146.5, "regularMarketDayLow": 135.12},
                "timestamp": [self.NOW - 109800, self.NOW - 23400],
                "indicators": {"quote": [{"open": [150.5, 143.5], "high": [151, high], "low": [148, low],
                                          "close": [148.5, close], "volume": [1, 2]}],
                               "adjclose": [{"adjclose": [148.5, close]}]}}

    def test_newest_day_is_not_lost(self):
        bars = data.parse(self.result(None))
        self.assertEqual(bars[-1], ["2026-12-22", 143.5, 146.5, 135.12, 137.85, 2])
        self.assertEqual(len(data.parse(self.result(138.0, 146, 135))), 2)

    def test_clock(self):
        times = dict(start=self.NOW - 23400, end=self.NOW, shift=-18000)
        hour = 3600
        self.assertEqual(data.forming_day(times, self.NOW - hour), "2026-12-22")
        self.assertIsNone(data.forming_day(times, self.NOW + 1))
        self.assertEqual(data.next_open_day(times, self.NOW - 8 * hour), "2026-12-22")
        self.assertEqual(data.next_open_day(times, self.NOW), "2026-12-23")
        self.assertEqual(data.next_open_day(times, self.NOW + 10 * hour), "2026-12-23")


class Account(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        config = dict(markets={s: dict(name=s, group="Test") for s in BARS}, benchmark="SPY", capital=10000, strategy=CFG)
        (root / "config.json").write_text(json.dumps(config))
        first = date.today() - timedelta(399)
        moved = {s: [[(first + timedelta(i)).isoformat()] + b[1:] for i, b in enumerate(rows)] for s, rows in BARS.items()}
        moved["SPY"] = moved["AAA"]
        times = dict(start=int(time.time()) - 90000, end=int(time.time()) - 66600, shift=0)
        self.desk = Desk(root, loader=lambda symbols, folder: ({s: moved[s] for s in symbols}, times))
        self.moved = moved

    def tearDown(self):
        self.folder.cleanup()

    def test_account_equals_backtest(self):
        self.desk.open()
        account = self.desk.account
        account["start"] = self.moved["SPY"][250][0]
        self.desk._save(account)
        a, b = self.desk.status()[0], self.desk.backtest(account["start"])[0]
        self.assertEqual(a["curve"], b["curve"])
        self.assertEqual(payload(self.desk, "desk", "")["mode"], "desk")

    def test_second_open_is_refused(self):
        self.desk.open()
        with self.assertRaises(SystemExit):
            self.desk.open()

    def test_unknown_market_is_refused(self):
        self.desk.open()
        with self.assertRaises(SystemExit):
            self.desk.rule("block", "typo", "ZZZ")

    def test_old_prices_stop_orders(self):
        self.desk.open()
        for rows in self.moved.values():
            del rows[-10:]
        r = self.desk.status()[0]
        self.assertEqual(r["orders"], [])
        self.assertIn("SPY", r["stale"])


if __name__ == "__main__":
    unittest.main()
