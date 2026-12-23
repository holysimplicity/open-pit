"""The whole strategy. Buy strength, size by risk, leave when the trend breaks.

Enter  when the close is the highest close of the last `entry` days.
Leave  when the close falls below the average of the last `exit` days.
Size   so that every position carries similar risk: calm assets get more money, wild ones less.

Several entry lengths vote together, so no single lucky setting decides.
"""
import math


class Trend:
    """Follows one asset, one close at a time."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.closes = []
        self.on = [False] * len(cfg["entry"])

    def update(self, close):
        self.closes.append(close)
        history = self.closes
        if len(history) < self.cfg["min_history"]:
            return
        for i, (entry, leave) in enumerate(zip(self.cfg["entry"], self.cfg["exit"])):
            tail = history[-leave:]
            if self.on[i]:
                self.on[i] = close >= sum(tail) / len(tail)
            else:
                self.on[i] = close >= max(history[-entry:])

    @property
    def strength(self):
        """Share of the entry lengths that want to be in, 0 to 1."""
        return sum(self.on) / len(self.on)

    @property
    def volatility(self):
        """Yearly volatility from the last 20 daily moves."""
        closes = self.closes[-21:]
        moves = [b / a - 1 for a, b in zip(closes, closes[1:])]
        if len(moves) < 5:
            return 1.0
        mean = sum(moves) / len(moves)
        return math.sqrt(sum((m - mean) ** 2 for m in moves) / (len(moves) - 1) * 252)


def target_weights(trends, cfg):
    """{symbol: Trend} -> {symbol: share of equity}. The sum never exceeds max_leverage."""
    weights = {}
    for symbol, trend in trends.items():
        if trend.strength:
            size = min(cfg["risk_per_asset"] / max(trend.volatility, 0.05), cfg["max_weight"])
            weights[symbol] = trend.strength * size
    total = sum(weights.values())
    if total > cfg["max_leverage"]:
        weights = {s: w * cfg["max_leverage"] / total for s, w in weights.items()}
    return weights
