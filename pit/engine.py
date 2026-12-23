"""One engine for everything: the backtest, the replay and the live paper account.

A signal is read at the close and filled at the next open, so no trade uses a price it could not
have seen. Costs: `cost` per side on every fill, `borrow` per year on money above 1x.

Rules are what the agent (or you) decided. They can only take risk away:
  block SYMBOL   go to zero in one market and stay out until `allow`
  stop           go to zero everywhere until `resume`
The drawdown guard does the same as `stop` when equity falls `max_drawdown` below its peak.
"""
from .strategy import Trend, target_weights


def changes(plan, held, prices, worth, cfg):
    """Yield (symbol, wanted quantity) for every position that has to move."""
    for symbol in sorted(set(held) | set(plan)):
        if symbol not in prices:
            continue
        price, have = prices[symbol], held.get(symbol, 0.0)
        want = plan.get(symbol, 0.0) * worth / price
        if want == have:
            continue
        if want and have and abs(want - have) * price < cfg["rebalance"] * worth:
            continue
        yield symbol, want


def run(bars, cfg, calendar, start=None, end=None, capital=1.0, rules=(), forming=None):
    """`forming` is a session that is still open: it fills orders but gives no signal."""
    index = {s: {b[0]: b for b in rows} for s, rows in bars.items()}
    trends = {s: Trend(cfg) for s in bars}
    rules = sorted(rules, key=lambda r: r["from"])
    cash, peak, guard, stopped = float(capital), float(capital), False, False
    held, last, opened, blocked, interest = {}, {}, {}, set(), 0.0
    fills, trades, curve, weights = [], [], [], {}

    def allowed():
        return {} if stopped or guard else {s: w for s, w in weights.items() if s not in blocked}

    def apply_rules(day):
        nonlocal stopped, guard, peak
        while rules and rules[0]["from"] <= day:
            rule = rules.pop(0)
            if rule["action"] == "block":
                blocked.add(rule["symbol"])
            elif rule["action"] == "allow":
                blocked.discard(rule["symbol"])
            elif rule["action"] == "stop":
                stopped = True
            elif rule["action"] == "resume":
                stopped, guard = False, False
                peak = curve[-1][1] if curve else peak

    for day in calendar:
        if end and day > end:
            break
        live = not start or day >= start
        today = {s: index[s][day] for s in bars if day in index[s]}

        if live:
            apply_rules(day)
            prices = {s: bar[1] for s, bar in today.items()}
            worth = cash + sum(q * prices.get(s, last.get(s, 0)) for s, q in held.items())
            for s, want in list(changes(allowed(), held, prices, worth, cfg)):
                price, have = prices[s], held.get(s, 0.0)
                flow = -(want - have) * price - abs(want - have) * price * cfg["cost"]
                cash += flow
                fills.append(dict(day=day, symbol=s, qty=want - have, price=price, cash=flow, held=want))
                if not have:
                    opened[s] = dict(day=day, price=price, cash=0.0)
                opened[s]["cash"] += flow
                if want:
                    held[s] = want
                else:
                    held.pop(s)
                    first = opened.pop(s)
                    trades.append(dict(symbol=s, opened=first["day"], closed=day, entry=first["price"],
                                       exit=price, move=price / first["price"] - 1, profit=first["cash"]))

        for s, bar in today.items():
            last[s] = bar[4]
            if day != forming:
                trends[s].update(bar[4])
        if live:
            fee = max(0.0, -cash) * cfg["borrow"] / 252
            cash, interest = cash - fee, interest + fee
            worth = cash + sum(q * last[s] for s, q in held.items())
            curve.append((day, worth))
            peak = max(peak, worth)
            guard = guard or worth < peak * (1 - cfg["max_drawdown"])
        if day != forming:
            weights = target_weights(trends, cfg)

    # rules written after the last bar count for the plan you see now
    apply_rules("9999")
    worth = curve[-1][1] if curve else float(capital)
    plan = allowed()
    return dict(
        curve=curve, fills=fills, trades=trades, equity=worth, cash=cash, peak=peak, interest=interest,
        guard=guard, stopped=stopped, blocked=sorted(blocked), weights=weights, plan=plan, last=last,
        positions={s: dict(qty=q, opened=opened[s]["day"], entry=opened[s]["price"], price=last[s],
                           value=q * last[s], profit=opened[s]["cash"] + q * last[s])
                   for s, q in held.items()},
        orders=[dict(symbol=s, qty=want - held.get(s, 0.0), value=(want - held.get(s, 0.0)) * last[s])
                for s, want in changes(plan, held, last, worth, cfg)],
        signals={s: dict(strength=t.strength, volatility=t.volatility, days=len(t.closes))
                 for s, t in trends.items()})


def stats(curve, capital=1.0):
    values = [capital] + [v for _, v in curve]
    moves = [b / a - 1 for a, b in zip(values, values[1:])]
    mean = sum(moves) / len(moves)
    spread = (sum((m - mean) ** 2 for m in moves) / len(moves)) ** 0.5
    peak, worst = 0.0, 0.0
    for v in values:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    growth = values[-1] / capital
    return dict(growth=growth, yearly=growth ** (252 / len(moves)) - 1, drawdown=worst,
                sharpe=mean / spread * 252 ** 0.5 if spread else 0.0)


def by_year(curve, capital=1.0):
    out, before = {}, capital
    for day, value in curve:
        out.setdefault(day[:4], [before, value])[1] = value
        before = value
    return {year: b / a - 1 for year, (a, b) in out.items()}


def hold(rows, start, end=None, capital=1.0):
    """Equity curve of buying one asset at the close before `start` and holding it."""
    before = [b[4] for b in rows if b[0] < start]
    base = before[-1] if before else rows[0][1]
    return [(b[0], capital * b[4] / base) for b in rows if b[0] >= start and (not end or b[0] <= end)]
