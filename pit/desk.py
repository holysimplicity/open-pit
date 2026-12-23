"""The paper account. State is a start date plus the rules; everything else is recomputed.

That way the account cannot drift from the backtest, and a computer that slept for a week
catches up by itself.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from . import data, engine

ROOT = Path(__file__).resolve().parent.parent
MAX_AGE = 5  # days without a new bar before the desk refuses to plan orders


class Desk:
    def __init__(self, root=ROOT, loader=data.load):
        self.root = Path(root)
        self.config = json.loads((self.root / "config.json").read_text(encoding="utf-8"))
        self.file = self.root / "state" / "account.json"
        self.loader = loader
        self.symbols = list(self.config["markets"])

    # state ------------------------------------------------------------------------------------
    @property
    def account(self):
        return json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else None

    def _save(self, account):
        self.file.parent.mkdir(exist_ok=True)
        draft = self.file.with_suffix(".tmp")
        draft.write_text(json.dumps(account, indent=2, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.file)

    def prices(self):
        bars, times = self.loader(self.symbols + [self.config["benchmark"]], self.root / "state" / "prices")
        return bars, times

    def open(self, capital=None):
        if self.account:
            raise SystemExit("An account already exists in state/account.json. Nothing was changed.")
        _, times = self.prices()
        account = dict(capital=float(capital or self.config["capital"]), start=data.next_open_day(times), rules=[])
        self._save(account)
        return account

    def rule(self, action, reason, symbol=None):
        account = self._need()
        if symbol and symbol not in self.symbols:
            raise SystemExit(f"{symbol} is not in config.json. Markets: {', '.join(self.symbols)}")
        _, times = self.prices()
        entry = {"from": data.next_open_day(times), "action": action, "reason": reason,
                 "written": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if symbol:
            entry["symbol"] = symbol
        account["rules"].append(entry)
        self._save(account)
        return entry

    def _need(self):
        account = self.account
        if not account:
            raise SystemExit("No account yet. Run: python -m pit open")
        return account

    # results ----------------------------------------------------------------------------------
    def _run(self, **options):
        bars, times = self.prices()
        self.times = times
        benchmark = bars.pop(self.config["benchmark"])
        calendar = [b[0] for b in benchmark]
        result = engine.run(bars, self.config["strategy"], calendar, forming=data.forming_day(times), **options)
        return result, bars, benchmark

    def status(self):
        account = self._need()
        result, bars, benchmark = self._run(start=account["start"], capital=account["capital"],
                                            rules=[dict(r) for r in account["rules"]])
        stale = sorted(s for s, rows in {**bars, self.config["benchmark"]: benchmark}.items()
                       if data.age(rows, self.times) > MAX_AGE)
        if stale:
            result["orders"] = []
        result.update(capital=account["capital"], start=account["start"], rules=account["rules"], stale=stale)
        return result, bars, benchmark

    def backtest(self, start, end=None, capital=None):
        capital = float(capital or self.config["capital"])
        result, bars, benchmark = self._run(start=start, end=end, capital=capital)
        result.update(capital=capital, start=start, rules=[], stale=[])
        return result, bars, benchmark
