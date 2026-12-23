"""Daily bars from Yahoo Finance's public chart endpoint. No API key. Cached on disk."""
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range={}&interval=1d"


def fetch(symbol, span="10y"):
    request = urllib.request.Request(
        URL.format(urllib.parse.quote(symbol), span), headers={"User-Agent": "open-pit/0.1"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)["chart"]["result"][0]
        except Exception as error:
            if attempt == 2:
                raise RuntimeError(f"could not load {symbol}: {error}") from error
            time.sleep(1.5 * (attempt + 1))


def parse(result):
    """Yahoo result -> [[day, open, high, low, close, volume], ...], adjusted for dividends."""
    quote = result["indicators"]["quote"][0]
    adjusted = result["indicators"].get("adjclose", [{}])[0].get("adjclose") or quote["close"]
    meta = result["meta"]
    shift = meta.get("gmtoffset", 0)
    bars = []
    for i, stamp in enumerate(result.get("timestamp", [])):
        row = [quote[k][i] for k in ("open", "high", "low", "close")]
        day = _day(stamp, shift).isoformat()
        final = adjusted[i]
        if row[3] is None and row[0] and day == _day(meta.get("regularMarketTime", 0), shift).isoformat():
            # For the newest session Yahoo leaves the table empty and puts the price in `meta`.
            final = row[3] = meta["regularMarketPrice"]
            row[1] = max(row[0], row[3], row[1] or 0, meta.get("regularMarketDayHigh") or 0)
            row[2] = min(x for x in (row[0], row[3], row[2], meta.get("regularMarketDayLow")) if x)
        if None in row or final is None or row[3] <= 0:
            continue
        ratio = final / row[3]
        bar = [day] + [round(v * ratio, 6) for v in row] + [quote["volume"][i] or 0]
        if bars and bars[-1][0] == day:
            bars[-1] = bar
        else:
            bars.append(bar)
    return bars


def session(result):
    """Opening and closing time of the session Yahoo reports, as unix seconds, plus the UTC offset."""
    meta = result["meta"]
    regular = meta.get("currentTradingPeriod", {}).get("regular", {})
    return dict(start=regular.get("start", 0), end=regular.get("end", 0), shift=meta.get("gmtoffset", 0))


def load(symbols, folder, max_age=900):
    """Return ({symbol: bars}, session). Uses the cache when it is younger than max_age seconds."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def one(symbol):
        path = folder / f"{symbol.replace('=', '_')}.json"
        if path.exists() and time.time() - path.stat().st_mtime < max_age:
            return symbol, json.loads(path.read_text())
        result = fetch(symbol)
        saved = dict(bars=parse(result), session=session(result))
        path.write_text(json.dumps(saved))
        return symbol, saved

    with ThreadPoolExecutor(4) as pool:
        loaded = dict(pool.map(one, symbols))
    return {s: v["bars"] for s, v in loaded.items()}, loaded[symbols[-1]]["session"]


def _day(stamp, shift):
    return datetime.fromtimestamp(stamp + shift, timezone.utc).date()


def forming_day(times, now=None):
    """The session that is open right now, or None."""
    now = now or time.time()
    if times["start"] <= now < times["end"]:
        return _day(times["start"], times["shift"]).isoformat()
    return None


def next_open_day(times, now=None):
    """First day whose opening price is still in the future. New rules count from here."""
    local = (now or time.time()) + times["shift"]
    day = _day(local, 0)
    if local % 86400 >= (times["start"] + times["shift"]) % 86400:
        day += timedelta(days=1)
    return day.isoformat()


def age(bars, times, now=None):
    """Days between today in New York and the newest bar."""
    today = _day(now or time.time(), times["shift"])
    return (today - datetime.fromisoformat(bars[-1][0]).date()).days
