"""Rebuild docs/results.md and docs/equity.svg from real prices: python tools/make_docs.py"""
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pit import data, engine  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text())
CORE = list(CONFIG["markets"])
FUNDS = ["GLD", "SLV", "CPER", "USO", "BNO", "UNG"]
# Ten of the largest US companies at the end of 2016, before the test starts.
LARGE = ["AAPL", "GOOGL", "MSFT", "AMZN", "META", "XOM", "JNJ", "JPM", "BRK-B", "GE"]
START, SPLIT = "2017-06-01", "2023-01-01"
BASE = CONFIG["strategy"]
TESTS = [
    ("**Default**", CORE, {}),
    ("Costs three times higher", CORE, dict(cost=0.0015)),
    ("One entry length: 20 days", CORE, dict(entry=[20], exit=[20])),
    ("One entry length: 50 days", CORE, dict(entry=[50], exit=[30])),
    ("One entry length: 100 days", CORE, dict(entry=[100], exit=[50])),
    ("Stocks picked in 2016 instead", LARGE + FUNDS, {}),
    ("Metals, oil and gas only", FUNDS, {}),
    ("Up to 2x borrowed money", CORE, dict(risk_per_asset=0.3, max_leverage=2.0, max_drawdown=0.6)),
]


def test(job):
    name, symbols, change = job
    bars, _ = data.load(symbols + ["SPY"], ROOT / "state" / "prices", max_age=86400)
    calendar = [b[0] for b in bars["SPY"]]
    chosen = {s: bars[s] for s in symbols}
    cfg = dict(BASE, **change)
    whole = engine.run(chosen, cfg, calendar, START)
    parts = [engine.stats(engine.run(chosen, cfg, calendar, a, b)["curve"])["growth"]
             for a, b in ((START, "2022-12-31"), (SPLIT, None))]
    return name, engine.stats(whole["curve"]), parts, whole["curve"], len(whole["trades"])


def svg(ours, spy):
    W, H, L, R, T, B = 1200, 480, 70, 150, 40, 50
    top = max(v for _, v in ours) * 10000
    y = lambda v: T + (math.log(top) - math.log(v * 10000)) / (math.log(top) - math.log(8000)) * (H - T - B)
    x = lambda i: L + i / (len(ours) - 1) * (W - L - R)
    line = lambda c: "M" + "L".join(f"{x(i):.1f} {y(v):.1f}" for i, (_, v) in enumerate(c) if i % 3 == 0 or i == len(c) - 1)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Trebuchet MS,sans-serif" font-size="15">',
           f'<rect width="{W}" height="{H}" rx="10" fill="#0f0f0f"/>']
    for v in (1, 2, 5, 10, 20):
        if v * 10000 < top:
            out.append(f'<path d="M{L} {y(v):.1f}H{W - R}" stroke="#242424"/><text x="{L - 10}" y="{y(v) + 5:.1f}" fill="#8c8c8c" text-anchor="end">${v * 10}k</text>')
    seen = set()
    for i, (day, _) in enumerate(ours):
        if day[:4] not in seen:
            seen.add(day[:4])
            if day[5:7] == "01":
                out.append(f'<text x="{x(i):.1f}" y="{H - 20}" fill="#8c8c8c" text-anchor="middle">{day[:4]}</text>')
    for curve, color, name, width in ((spy, "#8c8c8c", "SPY", 2), (ours, "#089981", "open-pit", 3)):
        end = curve[-1][1]
        out.append(f'<path d="{line(curve)}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"/>'
                   f'<text x="{W - R + 12}" y="{y(end):.1f}" fill="#dbdbdb" font-weight="700" font-size="18">${end * 10000:,.0f}</text>'
                   f'<text x="{W - R + 12}" y="{y(end) + 20:.1f}" fill="{color}">{name}</text>')
    return "\n".join(out) + "\n</svg>\n"


def main():
    data.load(list(dict.fromkeys(CORE + LARGE + ["SPY"])), ROOT / "state" / "prices", max_age=86400)
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(test, TESTS))
    spy = engine.hold(data.load(["SPY"], ROOT / "state" / "prices", max_age=86400)[0]["SPY"], START)
    ours = rows[0][3]
    s = engine.stats(spy)
    halves = [engine.stats(engine.hold(data.load(["SPY"], ROOT / "state" / "prices", max_age=86400)[0]["SPY"], a, b))["growth"]
              for a, b in ((START, "2022-12-31"), (SPLIT, None))]
    (ROOT / "docs" / "equity.svg").write_text(svg(ours, spy), encoding="utf-8")
    peak = max(v for _, v in ours)
    line = lambda n, z, p: f"| {n} | x{z['growth']:.2f} | {z['yearly'] * 100:.1f}% | {z['drawdown'] * 100:.0f}% | {z['sharpe']:.2f} | x{p[0]:.2f} | x{p[1]:.2f} |"
    text = ["# Backtest results", "", f"{ours[0][0]} to {ours[-1][0]}. Made by `python tools/make_docs.py`. Prices: Yahoo Finance, adjusted for dividends.", "",
            "| Test | Growth | Per year | Worst drop | Sharpe | 2017-22 | 2023-26 |", "|---|--:|--:|--:|--:|--:|--:|"]
    text += [line(n, z, p) for n, z, p, _, _ in rows] + [line("SPY, buy and hold", s, halves), "",
             "| Year | open-pit | SPY |", "|---|--:|--:|"]
    a, b = engine.by_year(ours), engine.by_year(spy)
    text += [f"| {k} | {a[k] * 100:+.1f}% | {b[k] * 100:+.1f}% |" for k in a]
    text += ["", f"Closed trades: {rows[0][4]}. On the last day the account was {100 * (1 - ours[-1][1] / peak):.0f}% below its peak."]
    (ROOT / "docs" / "results.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))


if __name__ == "__main__":
    main()
