"""python -m pit <command>"""
import argparse
import json

from . import engine
from .desk import Desk


def money(v):
    return f"{'-' if v < 0 else ''}${abs(v):,.2f}"


def pct(v):
    return f"{v * 100:+.1f}%"


def brief(desk, as_json):
    r, _, benchmark = desk.status()
    names = desk.config["markets"]
    if as_json:
        keep = ("capital", "start", "equity", "cash", "peak", "guard", "stopped", "blocked", "positions",
                "orders", "signals", "rules", "stale")
        print(json.dumps({k: r[k] for k in keep}, indent=2, ensure_ascii=False))
        return
    print(f"Equity {money(r['equity'])}   since {r['start']}: {pct(r['equity'] / r['capital'] - 1)}   cash {money(r['cash'])}")
    if r["stopped"] or r["guard"]:
        print("TRADING IS OFF:", "stopped by a rule" if r["stopped"] else "drawdown guard", "(python -m pit resume)")
    if r["stale"]:
        print("OLD PRICES, no orders planned:", ", ".join(r["stale"]))
    if r["blocked"]:
        print("Blocked:", ", ".join(r["blocked"]))
    print("\nPositions")
    for s, p in sorted(r["positions"].items(), key=lambda x: -x[1]["value"]):
        print(f"  {s:5} {money(p['value']):>12}  since {p['opened']}  {pct(p['price'] / p['entry'] - 1):>7}  {money(p['profit']):>11}")
    if not r["positions"]:
        print("  none")
    print("\nOrders for the next open")
    for o in r["orders"]:
        print(f"  {'BUY ' if o['qty'] > 0 else 'SELL'} {o['symbol']:5} {money(abs(o['value'])):>12}  {names[o['symbol']]['name']}")
    if not r["orders"]:
        print("  none")
    print("\nTrend strength")
    for s, x in r["signals"].items():
        note = "  short history" if x["days"] < 100 else ""
        print(f"  {s:5} {'#' * round(x['strength'] * 3):3}  volatility {x['volatility'] * 100:4.0f}%{note}")


def backtest(desk, start, end, capital):
    r, _, benchmark = desk.backtest(start, end, capital)
    other = engine.hold(benchmark, start, end, r["capital"])
    a, b = engine.stats(r["curve"], r["capital"]), engine.stats(other, r["capital"])
    name = desk.config["benchmark"]
    wins = [t for t in r["trades"] if t["profit"] > 0]
    print(f"{r['curve'][0][0]} to {r['curve'][-1][0]}, {len(r['trades'])} closed trades, {len(wins)} won\n")
    print(f"{'':16}{'open-pit':>14}{name:>14}")
    print(f"{'Final equity':16}{money(r['equity']):>14}{money(other[-1][1]):>14}")
    for label, key, form in (("Growth", "growth", "x{:.2f}"), ("Per year", "yearly", "{:+.1%}"),
                             ("Worst drop", "drawdown", "-{:.0%}"), ("Sharpe", "sharpe", "{:.2f}")):
        print(f"{label:16}{form.format(a[key]):>14}{form.format(b[key]):>14}")
    print()
    x, y = engine.by_year(r["curve"], r["capital"]), engine.by_year(other, r["capital"])
    for year in x:
        print(f"{year:16}{pct(x[year]):>14}{pct(y[year]):>14}")


def main():
    p = argparse.ArgumentParser(prog="python -m pit", description="Paper trading desk for stocks, metals, oil and gas.")
    c = p.add_subparsers(dest="command", required=True)
    x = c.add_parser("open", help="open a paper account")
    x.add_argument("--capital", type=float)
    x = c.add_parser("brief", help="equity, positions and the orders for the next open")
    x.add_argument("--json", action="store_true")
    for name, text in (("block", "leave one market and stay out"), ("allow", "lift a block")):
        x = c.add_parser(name, help=text)
        x.add_argument("symbol", type=str.upper)
        x.add_argument("--reason", required=True)
    for name, text in (("stop", "leave every market"), ("resume", "start trading again")):
        x = c.add_parser(name, help=text)
        x.add_argument("--reason", required=True)
    x = c.add_parser("backtest", help="test the strategy on past prices")
    x.add_argument("--start", default="2017-06-01")
    x.add_argument("--end")
    x.add_argument("--capital", type=float)
    x = c.add_parser("terminal", help="open the terminal in your browser")
    x.add_argument("--port", type=int, default=8777)
    x.add_argument("--no-browser", action="store_true")
    a = p.parse_args()

    desk = Desk()
    if a.command == "open":
        account = desk.open(a.capital)
        print(f"Paper account opened with {money(account['capital'])}. First session: {account['start']}.\n")
        brief(desk, False)
    elif a.command == "brief":
        brief(desk, a.json)
    elif a.command in ("block", "allow", "stop", "resume"):
        rule = desk.rule(a.command, a.reason, getattr(a, "symbol", None))
        print(f"Saved: {a.command} {rule.get('symbol', '')} from the open of {rule['from']}. Reason: {a.reason}")
    elif a.command == "backtest":
        backtest(desk, a.start, a.end, a.capital)
    elif a.command == "terminal":
        from .terminal import serve
        serve(desk, a.port, not a.no_browser)


if __name__ == "__main__":
    main()
