# Skill: yfinance Scanner (Regime / RSI Detection)

## What this covers
Fetching OHLCV data from yfinance, calculating technical indicators (RSI, EMA, StochRSI)
with plain pandas — no external TA library — and classifying market regime across two
timeframes. Covers the full scanner + scheduler pipeline as implemented in regime-flip-indicator.

---

## Project file layout

```
backend/app/
├── scanner.py     # data fetch, indicators, regime classification, scan_all_tickers
└── scheduler.py   # APScheduler job that calls scanner + writes to DB
```

---

## Ticker naming

yfinance uses Yahoo Finance symbol format. These are the tested formats:

| Type | Format | Examples | Notes |
|---|---|---|---|
| US equity | Bare ticker | `AAPL`, `NVDA`, `TSLA` | Always works |
| Crypto | `{COIN}-USD` | `BTC-USD`, `SOL-USD`, `ETH-USD` | Requires `_safe_download` fallback — see gotchas |
| Futures (front-month) | `{ROOT}=F` | `GC=F` (Gold), `SI=F` (Silver), `CL=F` (Crude) | Front-month contract only; rolls automatically |
| ETF | Bare ticker | `SPY`, `QQQ`, `GLD` | Works like equity |
| ADR / foreign | Bare ticker | `TSM`, `ASML` | Works; data may lag a day due to timezone |
| OTC / pink sheet | `{TICKER}F` | `NPPTF` | May have sparse data; handle empty DataFrame |

Symbols are stored and passed **uppercase**. yfinance is case-insensitive but the DB
and frontend both treat symbols as uppercase strings.

---

## Download pattern

```python
import yfinance as yf

# Basic download — auto_adjust removes the Adj Close column and adjusts for splits/dividends
daily_df = yf.download(
    symbol,
    period="1y",       # lookback window
    interval="1d",     # bar size
    auto_adjust=True,
    progress=False,    # suppress tqdm progress bar (essential server-side)
)
weekly_df = yf.download(
    symbol,
    period="2y",       # need more history for 200-period weekly EMA
    interval="1wk",
    auto_adjust=True,
    progress=False,
)
```

**Period / interval combinations that work:**

| interval | max period | Min bars for 200 EMA |
|---|---|---|
| `1d` | `5y` | `1y` (≈252 bars) |
| `1wk` | `5y` | `2y` (≈104 bars) |
| `1h` | `730d` | N/A |

Always use `period=` (relative lookback), not `start=`/`end=` date strings, for scheduled
jobs. Date strings require updating as time passes; periods are always relative to today.

---

## `_flatten_columns` — the most important function

yfinance sometimes returns a `MultiIndex` DataFrame even for a single ticker. This happens
inconsistently across versions and ticker types. The symptom: `df["Close"]` raises `KeyError`
because the column is actually `("Close", "AAPL")`.

```python
def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Flatten MultiIndex columns that yfinance sometimes returns for single tickers."""
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df
```

**Always call this immediately after every `yf.download()`**, before accessing any column:

```python
daily_df  = yf.download(symbol, period="1y", interval="1d",  auto_adjust=True, progress=False)
weekly_df = yf.download(symbol, period="2y", interval="1wk", auto_adjust=True, progress=False)

if daily_df.empty or weekly_df.empty:
    raise ValueError(f"No data returned for {symbol}")

daily_df  = _flatten_columns(daily_df)
weekly_df = _flatten_columns(weekly_df)

daily_close  = daily_df["Close"].dropna()
weekly_close = weekly_df["Close"].dropna()
```

Note the empty check **before** flattening — `_flatten_columns` on an empty DataFrame is safe
but `df["Close"]` on an empty DataFrame returns an empty Series, not an error, which then
produces NaN indicators silently.

### Why `get_level_values(0)` and not joining levels

`df.columns.get_level_values(0)` takes only the first level of the MultiIndex (the OHLCV field name).
Alternative approaches like `["_".join(c) for c in df.columns]` produce `Close_AAPL` — which then
requires stripping the suffix everywhere. Just take level 0.

---

## Indicator calculations (no external TA library)

All indicators are implemented inline with pandas. This avoids TA-Lib C dependency and keeps
the requirements.txt minimal.

### RSI (Wilder smoothing)

```python
def _calc_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta    = series.diff()
    gain     = delta.clip(lower=0)
    loss     = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs       = avg_gain / avg_loss.replace(0, float("inf"))
    return 100 - (100 / (1 + rs))
```

Wilder's original RSI uses a modified EMA with `alpha = 1/period` (`adjust=False`).
This is different from a standard EMA (`alpha = 2/(period+1)`). Using a standard EMA
produces RSI values that differ slightly from TradingView / Bloomberg — use Wilder's.

`avg_loss.replace(0, float("inf"))` handles the edge case where there are no losing bars
in the window — otherwise division produces `inf` RSI, which then breaks `100 - (100/(1+inf))`.
`1/inf = 0`, so `100 - 0 = 100` correctly (overbought, no losses).

### EMA

```python
ema20  = close.ewm(span=20,  adjust=False).mean()
ema200 = close.ewm(span=200, adjust=False).mean()
```

`adjust=False` uses the recursive EMA formula (same as most charting platforms).
`adjust=True` (pandas default) uses the expanding weighted average, which differs for
the first ~`span` bars and then converges. For regime detection, `adjust=False` is correct.

**Minimum data requirement:** EMA-200 needs at least 200 bars to be meaningful. At fewer bars,
the EMA is heavily influenced by the starting price. For `interval="1wk"`, use `period="2y"`
(≈104 bars) — the EMA-200 won't be fully converged but it's directionally correct.
For `interval="1d"`, use `period="1y"` (≈252 bars) — more than enough.

### StochRSI (normalized to 0–2 scale)

```python
def _calc_stoch_rsi(rsi: pd.Series, period: int = 14, smooth: int = 3) -> pd.Series:
    """StochRSI normalized to 0–2 scale, smoothed with a 3-period SMA."""
    rsi_min   = rsi.rolling(period).min()
    rsi_max   = rsi.rolling(period).max()
    rsi_range = (rsi_max - rsi_min).replace(0, float("nan"))
    stoch     = (rsi - rsi_min) / rsi_range * 2  # 0–2 scale
    return stoch.rolling(smooth).mean()
```

Standard StochRSI is 0–1. This implementation uses a 0–2 scale so the mid-point (1.0)
maps cleanly to "neutral momentum". The regime thresholds (`stoch_now > 1.3` for extended,
`stoch_now > 0.5` for momentum) were tuned against this scale.

`rsi_range.replace(0, float("nan"))` prevents division by zero when RSI is flat for the full
rolling window (common in low-volatility periods or fresh tickers with few bars).

### EMA slope

```python
ema20_slope = float((ema20.iloc[-1] - ema20.iloc[-4]) / ema20.iloc[-4] * 100)
```

3-bar lookback (iloc[-1] vs iloc[-4] = today vs 3 bars ago) expressed as a percentage change.
A slope above +0.1% signals upward momentum; below 0% signals declining trend.
Using 3 bars rather than 1 smooths out single-day noise.

---

## Regime classification

```python
def _classify_regime(close: pd.Series) -> dict:
    ema20  = close.ewm(span=20,  adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()
    rsi    = _calc_rsi(close)
    stoch  = _calc_stoch_rsi(rsi)

    price      = float(close.iloc[-1])
    ema20_now  = float(ema20.iloc[-1])
    ema200_now = float(ema200.iloc[-1])
    rsi_now    = float(rsi.iloc[-1])
    stoch_now  = float(stoch.iloc[-1]) if not pd.isna(stoch.iloc[-1]) else 0.0

    ema20_slope = float((ema20.iloc[-1] - ema20.iloc[-4]) / ema20.iloc[-4] * 100)
    rsi_rising  = bool(rsi.iloc[-1] > rsi.iloc[-3])
    near_ema200 = abs(price - ema200_now) / ema200_now < 0.05

    if price > ema200_now and rsi_now > 72 and stoch_now > 1.3:
        regime = "BULL_EXTENDED"
    elif price > ema200_now and float(ema20_slope) > 0.1 and rsi_now > 55 and stoch_now > 0.5:
        regime = "BULL_MOMENTUM"
    elif price > ema200_now and 40 <= rsi_now <= 55:
        regime = "CORRECTION"
    elif near_ema200 and rsi_now < 45 and rsi_rising:
        regime = "ACCUMULATION"
    elif price > ema200_now and stoch_now > 1.3 and not rsi_rising:
        regime = "DISTRIBUTION"
    elif price < ema200_now and float(ema20_slope) < 0 and rsi_now < 50:
        regime = "MACRO_BEAR"
    else:
        regime = "NEUTRAL"

    return {
        "regime":      regime,
        "price":       round(price, 2),
        "ema200":      round(ema200_now, 2),
        "ema20":       round(ema20_now, 2),
        "ema20_slope": round(ema20_slope, 4),
        "rsi":         round(rsi_now, 2),
        "stoch_rsi":   round(stoch_now, 3),
    }
```

### Regime table

| Regime | Price vs EMA200 | EMA20 slope | RSI | StochRSI |
|---|---|---|---|---|
| `BULL_EXTENDED` | Above | — | > 72 | > 1.3 |
| `BULL_MOMENTUM` | Above | > 0.1% | > 55 | > 0.5 |
| `CORRECTION` | Above | — | 40–55 | — |
| `ACCUMULATION` | Near (±5%) | — | < 45, rising | — |
| `DISTRIBUTION` | Above | — | — | > 1.3, not rising |
| `MACRO_BEAR` | Below | < 0% | < 50 | — |
| `NEUTRAL` | Any | Any | Any | Any (catch-all) |

Conditions are checked top-to-bottom — first match wins.

### Two-timeframe combination map

`scan_ticker` runs `_classify_regime` on both daily and weekly data, then combines:

```python
COMBINED_MAP = {
    ("BULL_MOMENTUM",  "BULL_MOMENTUM"): "STRONG_BULL",
    ("BULL_EXTENDED",  "BULL_MOMENTUM"): "STRONG_BULL",
    ("BULL_EXTENDED",  "BULL_EXTENDED"): "STRONG_BULL",
    ("CORRECTION",     "BULL_MOMENTUM"): "BULL_DIPS",
    ("ACCUMULATION",   "BULL_MOMENTUM"): "BULL_DIPS",
    ("BULL_MOMENTUM",  "CORRECTION"):    "BEAR_RALLY",
    ("BULL_MOMENTUM",  "NEUTRAL"):       "BEAR_RALLY",
    ("BULL_EXTENDED",  "CORRECTION"):    "DISTRIBUTION",
    ("BULL_EXTENDED",  "NEUTRAL"):       "BEAR_RALLY",
    ("MACRO_BEAR",     "MACRO_BEAR"):    "STRONG_BEAR",
    ("CORRECTION",     "MACRO_BEAR"):    "STRONG_BEAR",
    ("DISTRIBUTION",   "BULL_MOMENTUM"): "DISTRIBUTION",
    ("DISTRIBUTION",   "NEUTRAL"):       "DISTRIBUTION",
}
```

Pairs not in the map default to `"NEUTRAL"`:
```python
combined = COMBINED_MAP.get((daily_regime, weekly_regime), "NEUTRAL")
```

The weekly regime acts as a trend filter. A bullish daily signal inside a bearish weekly
regime produces `BEAR_RALLY`, not `STRONG_BULL`. This prevents false positives during
relief rallies in a downtrend.

---

## Full scan_ticker function

```python
def scan_ticker(symbol: str) -> dict:
    daily_df  = yf.download(symbol, period="1y",  interval="1d",  auto_adjust=True, progress=False)
    weekly_df = yf.download(symbol, period="2y",  interval="1wk", auto_adjust=True, progress=False)

    if daily_df.empty or weekly_df.empty:
        raise ValueError(f"No data returned for {symbol}")

    daily_df  = _flatten_columns(daily_df)
    weekly_df = _flatten_columns(weekly_df)

    daily_close  = daily_df["Close"].dropna()
    weekly_close = weekly_df["Close"].dropna()

    daily_result  = _classify_regime(daily_close)
    weekly_result = _classify_regime(weekly_close)

    daily_regime  = daily_result["regime"]
    weekly_regime = weekly_result["regime"]
    combined      = COMBINED_MAP.get((daily_regime, weekly_regime), "NEUTRAL")

    return {
        "symbol":          symbol,
        "daily_regime":    daily_regime,
        "weekly_regime":   weekly_regime,
        "combined_regime": combined,
        "rsi_1d":          daily_result["rsi"],
        "rsi_1w":          weekly_result["rsi"],
        "price":           daily_result["price"],
        "ema200_daily":    daily_result["ema200"],
        "stoch_rsi_daily": daily_result["stoch_rsi"],
        "scanned_at":      datetime.utcnow().isoformat(),
    }
```

---

## scan_all_tickers — bulk runner

```python
def scan_all_tickers(symbols: list[str]) -> list[dict]:
    results = []
    for symbol in symbols:
        try:
            result = scan_ticker(symbol)
            results.append(result)
            print(
                f"[scanner] {symbol}: {result['combined_regime']} "
                f"(1d={result['daily_regime']}, 1w={result['weekly_regime']})",
                flush=True,
            )
        except Exception as e:
            print(f"[scanner] Error scanning {symbol}: {e}", flush=True)
    return results
```

Each ticker is wrapped in its own `try/except`. One bad ticker (delisted, bad symbol, yfinance
timeout) must not abort the rest. `flush=True` forces the print to appear in Railway logs
immediately rather than being buffered.

---

## Scheduler pattern (full implementation)

```python
# backend/app/scheduler.py
import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)


def run_scan_job():
    # Lazy imports — avoids circular import at module load time
    from app.db import get_watchlist, insert_scan, insert_flip, get_latest_combined_regime
    from app.scanner import scan_all_tickers

    try:
        watchlist = get_watchlist()
        symbols   = [w["symbol"] for w in watchlist]
        if not symbols:
            logger.info("[scheduler] Watchlist empty — nothing to scan")
            return

        logger.info(f"[scheduler] Scanning {len(symbols)} tickers")
        results = scan_all_tickers(symbols)

        written = 0
        for r in results:
            try:                                              # ← per-ticker isolation
                prev_regime = get_latest_combined_regime(r["symbol"])
                insert_scan(r)
                logger.info(f"[scheduler] Wrote scan for {r['symbol']}")
                written += 1
                if prev_regime and prev_regime != r["combined_regime"]:
                    insert_flip(
                        symbol=r["symbol"],
                        prev_regime=prev_regime,
                        new_regime=r["combined_regime"],
                        price=r["price"],
                    )
                    logger.info(f"[scheduler] FLIP {r['symbol']}: {prev_regime} → {r['combined_regime']}")
            except Exception as e:
                logger.error(f"[scheduler] DB write failed for {r['symbol']}: {e}", exc_info=True)

        logger.info(f"[scheduler] Done — {written}/{len(results)} tickers written")
    except Exception as e:
        logger.error(f"[scheduler] Scan job failed: {e}", exc_info=True)


def create_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="America/New_York")

    scheduler.add_job(
        run_scan_job,
        trigger=CronTrigger(day_of_week="mon-fri", hour=9,  minute=30,
                            timezone="America/New_York"),
        id="morning_regime_scan",
        name="Morning Regime Scan (9:30 AM ET)",
        replace_existing=True,
    )
    scheduler.add_job(
        run_scan_job,
        trigger=CronTrigger(day_of_week="mon-fri", hour=16, minute=30,
                            timezone="America/New_York"),
        id="evening_regime_scan",
        name="Evening Regime Scan (4:30 PM ET)",
        replace_existing=True,
    )

    return scheduler
```

### Scheduler design decisions

**Lazy imports in `run_scan_job`:** `from app.db import ...` is inside the function body, not
at module top-level. This avoids circular import errors — `scheduler.py` is imported by
`main.py` during startup, before the DB connection is verified. If the import were top-level,
a missing `DATABASE_URL` would crash the whole startup.

**Two jobs (9:30 AM + 4:30 PM ET):** Market open catches overnight moves; market close captures
the day's final regime. A single end-of-day job left the dashboard stale all morning.

**`replace_existing=True`:** Prevents duplicate jobs if `create_scheduler()` is somehow called
twice (e.g., during hot-reload in development). Without it, a second call adds a second job
with the same `id`, which raises `ConflictingIdError`.

**`BackgroundScheduler` not `AsyncIOScheduler`:** FastAPI is async but the scan job is entirely
synchronous (psycopg2 + yfinance are blocking). `BackgroundScheduler` runs the job in a thread
pool, which is correct. `AsyncIOScheduler` would require the job to be an async function and
would block the event loop if any call inside it blocks.

**`day_of_week="mon-fri"`:** Markets are closed on weekends. yfinance still returns data on
weekends (the last trading day's OHLC), so scans would succeed but produce stale results and
waste yfinance quota. Restrict to weekdays.

### Manual trigger endpoint (for testing and ops)

```python
# backend/app/main.py
import threading

@app.post("/api/scan/run")
def trigger_scan():
    from app.scheduler import run_scan_job
    threading.Thread(target=run_scan_job, daemon=True).start()
    return {"status": "scan started"}
```

Runs the job immediately in a daemon thread. Returns immediately — the scan takes 30–90 seconds
for a 40-ticker watchlist. `daemon=True` means the thread won't prevent the process from exiting.

### Debug endpoint (single ticker)

```python
@app.get("/api/scan/test/{symbol}")
def test_scan(symbol: str):
    from app.scanner import scan_ticker
    try:
        return scan_ticker(symbol)
    except Exception as e:
        return {"error": str(e), "symbol": symbol}
```

Returns the full `scan_ticker` output dict for one symbol. Use this to verify a new ticker
before adding it to the watchlist, or to diagnose why a ticker shows N/A after a scan.

---

## Known gotchas

### Crypto tickers return zero prices via `yf.download()`
`BTC-USD`, `SOL-USD`, and some other crypto tickers return a DataFrame where `Close` is all
zeros when downloaded via `yf.download()` with certain yfinance versions. The column flattening
collapses the MultiIndex incorrectly for these tickers. The symptom: `scan_ticker("BTC-USD")`
returns `{"price": 0.0, "rsi_1d": NaN, ...}`.

Fix — add a `_safe_download` fallback using the `Ticker` API, which bypasses the multi-ticker
column-flattening path:

```python
def _safe_download(symbol: str, period: str, interval: str) -> pd.DataFrame:
    df = yf.download(symbol, period=period, interval=interval,
                     auto_adjust=True, progress=False)
    df = _flatten_columns(df)
    if df.empty or "Close" not in df.columns or df["Close"].replace(0, None).isna().all():
        df = yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=True)
        df = _flatten_columns(df)
    return df
```

Replace `yf.download(...)` calls with `_safe_download(symbol, period, interval)`.

### Futures tickers (`GC=F`, `SI=F`) need the same fallback
Futures symbols work in yfinance with the `=F` suffix, but also sometimes trigger the
zero-price bug. Same `_safe_download` fix applies. The front-month contract rolls
automatically — you always get the most liquid contract without any special handling.

### yfinance returns stale prices on weekends
On Saturday and Sunday, `yf.download("AAPL", period="1d", interval="1d")` returns Friday's
closing data. The scan "succeeds" (no exception) but the `scanned_at` timestamp is today
(weekend) while the price is Friday's close. This is why the scheduler only runs Mon–Fri.

### Not enough bars for EMA-200
For a weekly chart, `period="1y"` gives ≈52 bars — far fewer than 200. The EMA-200 computed
on 52 bars is unreliable (heavily skewed by the first price in the window). Always use
`period="2y"` for weekly data.

For daily data, `period="1y"` gives ≈252 bars — enough for EMA-200 to be reasonably converged
(Wilder's EMA with period=200 has effective memory of ~400 bars, so 252 is still an
approximation, but directionally correct).

### `stoch.iloc[-1]` is NaN for short series
StochRSI requires `period` bars of RSI (which itself requires `period` bars of price deltas),
plus `smooth` bars for the final SMA — roughly `period * 2 + smooth` bars minimum. For short
series (OTC stocks with sparse data, new tickers), StochRSI may be NaN for the entire series.

Guard against this:
```python
stoch_now = float(stoch.iloc[-1]) if not pd.isna(stoch.iloc[-1]) else 0.0
```

### `progress=False` is essential server-side
Without it, yfinance writes a tqdm progress bar to stdout for every download call. In Railway
logs, this produces hundreds of lines of progress characters per scan run, making logs
unreadable and significantly inflating log storage.

### yfinance has no SLA and rate limits silently
There is no official yfinance API with rate limits or guarantees. Requests go to Yahoo Finance's
undocumented endpoints. If Yahoo returns an error or throttles:
- `yf.download()` may return an empty DataFrame (triggering your empty check)
- Or it may return partial data (some bars missing) without any exception

Always check `df.empty` after download. For bulk scans of many tickers, add a short sleep
between tickers if you hit consistent failures:
```python
import time
for symbol in symbols:
    result = scan_ticker(symbol)
    time.sleep(0.5)   # 500ms between tickers under sustained load
```

### The `print` vs `logger` inconsistency in scanner.py
`scanner.py` uses `print(flush=True)` while `scheduler.py` uses `logger.error/info`. Both
appear in Railway logs. For new projects, use `logging` consistently throughout — it allows
log level filtering and structured output. The `print` approach was simpler to add during
initial development and works fine in practice for Railway's log viewer.

---

## Adding a new ticker to the watchlist

```powershell
# Via API (Railway production)
Invoke-RestMethod -Method POST `
    -Uri "https://your-app.up.railway.app/api/watchlist" `
    -ContentType "application/json" `
    -Body '{"symbol":"GC=F","asset_type":"commodity"}'

# Verify it scans cleanly before the scheduler runs
Invoke-RestMethod -Uri "https://your-app.up.railway.app/api/scan/test/GC=F"

# Trigger a full scan to populate the DB immediately
Invoke-RestMethod -Method POST -Uri "https://your-app.up.railway.app/api/scan/run"
```

Always test a new ticker with `/api/scan/test/{symbol}` before adding it to the watchlist.
If the test endpoint returns `{"price": 0.0}` or `{"error": "..."}`, debug before adding —
a broken ticker in the watchlist silently contributes a failed row to every scan run.

---

## Known working versions

| Package | Version | Notes |
|---|---|---|
| yfinance | 1.3.0 | Crypto zero-price bug present; use `_safe_download` fallback |
| pandas | bundled with yfinance | MultiIndex flattening behavior may vary across versions |
| APScheduler | 3.10.4 | Use `BackgroundScheduler`, not `AsyncIOScheduler`, for sync jobs |
