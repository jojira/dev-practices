# Lessons Learned — Oracle AI

## Project type: Python + Flask + APScheduler + Alpaca + yfinance + PostgreSQL + Railway

---

## Architecture

### ✅ Subprocess-based scanner per scan run
`scheduler.py` launches `scanner.py` as a subprocess via `subprocess.Popen`. Each scan is a fresh Python process — no shared state, no memory leaks, no long-running coroutine issues. Errors in one scan don't corrupt the next.

### ✅ Per-ticker error isolation in scan loop
`fetch_ticker_data()` failures are caught individually. A bad ticker logs `FETCH_ERROR` and the rest of the scan proceeds. One broken symbol never kills the full watchlist.

### ✅ DB-based idempotency for duplicate scan firings
`_equities_ran_recently()` queries the `scans` table for any scan in the last 45 minutes. Blocks duplicate fires when Railway starts two worker replicas during a rolling deploy. 45-minute window is deliberately larger than the 30-minute scan interval to absorb clock drift.

### ✅ Calibration engine: background thread + polling
Long-running parameter optimization (~1,120 combinations) originally used SSE streaming. Railway's 5-minute HTTP timeout killed it. Replaced with a background thread that writes progress to a `calibration_jobs` DB table, and a `/api/calibration/<id>` polling endpoint clients hit every 2 seconds.

### ❌ In-memory idempotency guard fails on multi-process deploy
Original approach used a Python module-level variable to block duplicate scan runs. Failed silently when Railway started two worker processes — each had its own empty in-memory state and both fired.
**Fix:** DB-based lock (see above). Any idempotency guard that spans processes must live in the database.

### ❌ Legacy FastAPI pipeline left in repo
`main.py`, `sentinel.py`, `analyst.py` (original TradingView webhook pipeline) are still in the repo as dead code after the autonomous scanner superseded them. Creates confusion about which entry point is active.
**Fix:** Delete dead code on architectural pivots. Use a clear `DEPRECATED.md` if you need to preserve history.

### ❌ Flask dev server in production
`gunicorn` is in `requirements.txt` but `Procfile` uses `python dashboard.py` (Flask dev server). Railway logs show "WARNING: This is a development server." on every request.
**Fix:** `Procfile` should be: `web: gunicorn dashboard:app --workers 2 --timeout 120`

---

## Railway Deployment

### ❌ startCommand in railway.json overrides Procfile
Having both a `Procfile` and `startCommand` in `railway.json` caused Railway to ignore the `Procfile`. Fixed by removing `startCommand` entirely — only `build` settings remain in `railway.json`.
**Rule:** Never set `startCommand` in `railway.json` if you're using a `Procfile`.

### ❌ Railway HTTP connections killed after 5 minutes
Any streaming response (SSE, chunked transfer) hits Railway's 5-minute proxy timeout. SSE for long-running jobs always fails.
**Fix:** Use background thread + DB progress table + client-side polling for any operation that takes more than 4 minutes.

### ❌ Two worker instances during rolling deploy
Railway starts a new worker before killing the old one during redeployments. Both instances fire the scheduler simultaneously.
**Fix:** DB-based idempotency guards (see above). Never rely on in-memory state for deduplication.

### ❌ Ephemeral filesystem wiped rules.json on every deploy
`rules.json` edited via the dashboard UI was saved to Railway's ephemeral disk. Every redeploy wiped the changes.
**Fix:** Migrate config to PostgreSQL `settings` table with `JSONB` storage and `ON CONFLICT DO UPDATE`. `rules.json` becomes a seed file only — read once on first startup.

### ❌ Bootstrap CDN SRI hashes blocked by Railway
Adding `integrity="sha384-..."` and `crossorigin="anonymous"` to CDN `<link>` tags caused Railway's security headers to block loading.
**Fix:** Remove SRI attributes entirely when deploying to Railway.

### ✅ railway.json with nixpacks builder, no startCommand
Keep `railway.json` minimal: just `builder = "nixpacks"` under `[build]`. Let `Procfile` control all process definitions.

### ✅ Python version pinned in runtime.txt
`runtime.txt: python-3.11.9` prevents Railway from using a different Python version than tested locally. Critical when using SDKs with version-specific behavior (alpaca-py).

---

## yfinance Gotchas

### ❌ fast_info.last_price returns stale cached data
`yf.Ticker(symbol).fast_info.last_price` can return a price hours old.
**Fix:** Use `ticker.history(period="1d", interval="1m")` and take `hist["Close"].iloc[-1]`.

### ❌ Passing a custom requests.Session() breaks yfinance 1.3.0+
Passing `session=` to `yf.Ticker()` sounds like the right fix for stale prices but yfinance 1.3.0 requires `curl_cffi` under the hood and the custom session breaks it. Symptom: `Yahoo API requires curl_cffi`.
**Fix:** Do NOT pass `session=` to yfinance. Let it manage its own session.

### ❌ 1m bars return empty outside market hours
`ticker.history(period="1d", interval="1m")` returns empty during pre/post-market.
**Fix:** Fall back to `period="5d", interval="1d"` for pre/post-market price fetches.

### ❌ yfinance MultiIndex columns in newer versions
`yf.download()` returns MultiIndex columns (`("Close", "GOOG")`) in newer versions.
**Fix:** Detect and flatten: `df.columns = [col[0] for col in df.columns]` when `df.columns.nlevels > 1`.

### ❌ yfinance not pinned in requirements.txt
`yfinance` listed bare (no version constraint). A Railway redeploy can silently upgrade it and re-introduce session or column structure issues.
**Fix:** Pin: `yfinance>=1.3.0,<2.0`

### ❌ 1H RSI unavailable for full backtest windows
yfinance only provides ~60 days of hourly data per API call. The backtest approximates 1H RSI using a **6-period daily RSI** proxy. This causes ~30% variance between backtest signal count and live signal count.
**Lesson:** Document proxy approximations explicitly. Warn users when backtest methodology diverges from live logic.

---

## Alpaca API

### ❌ Missing /v2/ in all URL paths
Calls to `/positions`, `/account`, `/orders` returned 404 because `ALPACA_BASE_URL` was `https://paper-api.alpaca.markets` without the `/v2` segment.
**Fix:** Normalize in code:
```python
if not ALPACA_BASE_URL.rstrip("/").endswith("/v2"):
    ALPACA_BASE_URL = ALPACA_BASE_URL.rstrip("/") + "/v2"
```

### ❌ SELL quantity calculation used wrong unit
Sell order passed `size_pct` (fraction of shares-held) but executor interpreted it as dollar-fraction of portfolio. Wrong sell quantities resulted.
**Fix:** Caller computes `sell_qty = held_qty * sell_decimal` explicitly and passes `qty=sell_qty` to `execute_trade()`.

### ❌ Crypto symbols need dash-to-slash conversion
For Alpaca's crypto data endpoint, `SOL-USD` must become `SOL/USD`. For order placement, `SOL-USD` must become `SOLUSD`.
**Fix:** Handle in executor: `ticker.replace("-", "/")` for data, `ticker.replace("-", "")` for orders.

### ❌ alpaca-py SDK Python 3.14 incompatible locally
The SDK wouldn't connect locally (Python 3.14 incompatibility). Railway uses 3.11.9 (runtime.txt).
**Fix:** Use SDK only for order placement. Use raw `httpx` calls for data fetching where SDK is unreliable.

---

## Database

### ✅ Schema auto-migrates on startup with IF NOT EXISTS
`_ensure_tables()` uses `CREATE TABLE IF NOT EXISTS` and `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`. New columns added later (e.g., `macd_histogram`) require no migration script — just add the `ADD COLUMN IF NOT EXISTS` statement.

### ✅ ThreadedConnectionPool for Flask's multi-threaded requests
`psycopg2.pool.ThreadedConnectionPool(minconn=1, maxconn=5)` handles Flask's concurrent request threads safely.

### ✅ _get_pool() returns None when DATABASE_URL unset
Every write function is a no-op instead of a crash when Postgres isn't configured. Critical for local dev without a database.

### ✅ JSONB for rules config
`settings` table stores rules as `JSONB` with `ON CONFLICT (key) DO UPDATE`. Dashboard UI writes to DB; `rules.json` on disk is the seed file only.

### ❌ No P&L tracking across partial exits
`trades` table has `filled_price` and `filled_qty` but no `avg_entry_price` or `realized_plpc`. Dashboard win rate shows "—".
**Fix:** Add `positions` table to track open lots and compute realized P&L on close.

---

## Flask Templates (JS Escaping Traps)

### ❌ JavaScript in Python triple-quoted strings has a fatal escaping trap
All dashboard HTML is stored as Python triple-quoted strings. This caused **three separate silent script failures** across three pages (`/tickers`, `/rules`, `/calibrate`):

Single-quote nesting in `onclick` attributes breaks silently. Python's `"""` string containing JS like:
```python
"tbody.innerHTML += '<tr onclick=\'addTicker()\'>';"
```
The `\'` closes the surrounding JS single-quoted string, producing a syntax error that silently kills the entire `<script>` block.

**The three-part escaping rule:**
1. NEVER use single quotes inside `onclick` attributes. Use double quotes: `onclick="myFunc()"`.
2. NEVER use bare `\n` inside JS string literals in Python strings. Use `\\n`.
3. NEVER embed `JSON.stringify()` output in a single-quoted JS attribute. Store objects in a JS array and pass only an integer index in `onclick`.

**Smoke test:** On every Flask route, fetch the rendered HTML via test client and check that known function names appear. A missing function name means the script block failed to parse.

**Lesson:** Inline HTML templates in Python strings do not scale. Switch to Jinja2 `.html` files in a `templates/` directory at the start of any project with more than one page.

---

## Scheduler

### ❌ datetime.now(ET) returns wrong time on Railway (UTC environment)
`datetime.now(ET)` in Railway's UTC environment returned incorrect local time, causing pre-market scans to fire at 6:30–7:30 AM ET instead of 9:30 AM.
**Fix:** Always convert explicitly: `datetime.now(timezone.utc).astimezone(ET)`.

### ❌ schedule.clear() missing caused job accumulation
`schedule.every().hour.at(":30").do(equities_job)` was called multiple times on re-entry. Jobs accumulated and fired in parallel.
**Fix:** Call `schedule.clear()` before registering all jobs.

---

## MACD Calibration

### ❌ MACD + oversold RSI is logically incompatible
With MACD confirmation (`histogram > 0`) + RSI oversold entry, the calibration agent found 0 trades across all parameter combinations. When RSI is oversold, price has been falling — MACD histogram is almost certainly negative.
**Fix:** MACD disabled by default. Calibration engine tests both `macd_enabled: true` and `macd_enabled: false` separately.

---

## Recommendations for next time

1. **Use Jinja2 templates from day one** — never embed HTML/JS in Python triple-quoted strings.
2. **DB-based idempotency for any multi-process Railway job** — never use in-memory state.
3. **Use `timezone.utc` → `astimezone(ET)` everywhere** — never `datetime.now(ET)` directly.
4. **Pin yfinance** — `yfinance>=1.3.0,<2.0` in requirements.txt.
5. **Do NOT pass `session=` to yfinance** — let it manage its own session.
6. **Always use `ticker.history()` for live prices**, not `fast_info.last_price`.
7. **Remove `startCommand` from railway.json** — let `Procfile` control processes.
8. **Add P&L tracking table from day one** — `avg_entry_price`, `realized_plpc`, `open_lots`.
9. **Delete dead code on architectural pivots** — don't leave old pipeline files in the repo.
10. **Use gunicorn in production Procfile**, not the Flask dev server.
