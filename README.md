# open-pit

**A paper trading desk for stocks, metals, oil and gas, run by your AI agent.**

ANT, NVDA, SPCX, TSLA, MU, gold, silver, copper, WTI, Brent and natural gas.
Real prices, paper money, no API keys, nothing to install except Python.

![open-pit terminal](docs/terminal.png)

## Install in one message

Send this to Claude Code, Grok Bot or any agent that can run commands:

```text
Clone https://github.com/holysimplicity/open-pit, read AGENTS.md and set up the desk for me.
```

It runs the tests, shows you the backtest, asks how much paper money to start with, opens the
terminal, and offers to send you a brief every trading day.

## $10,000 since June 2017

![Equity curve](docs/equity.svg)

| | open-pit | SPY, buy and hold |
|---|--:|--:|
| Final equity | **$120,445** | $35,096 |
| Per year | 29.8% | 14.1% |
| Worst drop | 26% | 34% |
| 2022, a bad year for stocks | +5.6% | -18.2% |

This is a backtest from June 1, 2017 to December 22, 2026: past prices, no real money. Every signal is
read at the close and filled at the next open, with costs on every trade.
Run it yourself: `python -m pit backtest`.

**What makes this look better than it is**

- NVDA, TSLA and MU are in the list because we already know they went up. With ten of the largest US
  companies of 2016 instead, the result is x5.15, not x12.04. SPY made x3.51.
- The desk loses about 7 trades out of 10. A few long trends pay for everything.
- On December 22, 2026 it was 26% below its peak, the worst drop of the whole test. You could be starting
  in the middle of a bad stretch.

All tests, including triple costs and other settings: [docs/results.md](docs/results.md).

## How it works

```text
 prices ──► trend ──► size ──► risk ──► next open
 11 markets  code      code     agent     paper fill
```

1. **Trend.** Buy when the close is the highest in 20, 50 or 100 days. Each length is one vote.
2. **Size.** Calm markets get more money, wild ones less. No borrowing by default.
3. **Exit.** Sell when the close falls below its 20, 30 or 50 day average.
4. **Agent.** Reads the news before the open and can block a market, with a written reason.
5. **Guard.** If the account falls 35% below its peak, the desk sells everything and waits for you.

The agent can only take risk off. It has no command to buy, add or increase anything.
The whole strategy is [one short file](pit/strategy.py).

## The terminal

```bash
python -m pit open
python -m pit terminal
```

**Desk** shows your paper account. **Replay** plays the backtest day by day, from any year since 2017,
so you can watch every trade, the bad months included.

## Make it yours

Everything is in [config.json](config.json). Add any ticker Yahoo Finance knows, then run the backtest again:

```json
"PLTR": {"name": "Palantir", "group": "Stocks"}
```

`max_leverage` allows borrowed money. At 2x the same test made x60.93 with a 41% drop
(settings in [tools/make_docs.py](tools/make_docs.py)).

## Good to know

- Orders fill once a day, at the open. This is not a day trading bot: an hourly breakout version was
  tested too and lost money on 2026 prices.
- Metals, oil and gas are traded through funds (GLD, SLV, CPER, USO, BNO, UNG), so the costs of rolling
  futures are already in the price.
- ANT and SPCX were listed in 2026 and have little history. The desk trades them from day 15.
- Prices come from a free Yahoo endpoint that can be late or change. If they are more than 5 days old,
  the desk plans no orders.
- There is no broker connection and no real order can be sent.

Not financial advice. MIT license.
