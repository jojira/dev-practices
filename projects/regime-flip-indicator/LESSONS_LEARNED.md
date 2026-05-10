# Lessons Learned — Regime Flip Indicator

## Project type: FastAPI + React + Railway + PostgreSQL

## Architecture

### ✅ FastAPI serving React static files
Serving the React build from FastAPI on Railway eliminates CORS issues and simplifies deployment to one service. Use `StaticFiles` mount + catch-all route. Set `API_URL = ""` in React for relative URLs.

### ✅ APScheduler inside FastAPI lifespan
Running the scheduler in the FastAPI process is sufficient for twice-daily jobs. Use `BackgroundScheduler` with `CronTrigger`. No separate worker needed.

### ❌ Committing frontend build to repo
Committing `backend/static/` works but creates noise. Better: configure nixpacks to build frontend during Railway deploy.

## Database

### ❌ Manual schema creation caused column drift
Created tables manually in TablePlus, then wrote code with different column names. Cost 3+ hours debugging.
**Fix:** Always use migrations from day one. Never create tables manually.

### ❌ Reserved/ambiguous column names
Used `timestamp` as a column name — conflicts with SQL reserved words in some contexts. Used `active` instead of `is_active`. Used `from_regime`/`to_regime` in table but `prev_regime`/`new_regime` in code.
**Fix:** Use `created_at`, `scanned_at`, `is_active`, `prev_X`/`new_X` consistently.

### ❌ Railway Database tab unreliable for DDL
Railway's query editor appends `LIMIT 100` to queries, breaking DDL with `LIMIT`. Also silently fails some INSERTs.
**Fix:** Use debug API endpoints for schema inspection and changes.

### ❌ Asset type CHECK constraint blocked inserts
Original table had `CHECK (asset_type IN ('stock', 'crypto'))` but code sent `'equity'`. Silent failure.
**Fix:** Either drop constraints or ensure code matches constraint values from day one.

## Deployment

### ❌ .env.local baking localhost into production build
Frontend `.env.local` with `REACT_APP_API_URL=http://localhost:8000` was overriding code changes during build.
**Fix:** Delete `.env.local` before production builds. Use `API_URL = ""` hardcoded for Railway.

### ❌ Environment variable on wrong Railway service
Added `DATABASE_URL` to Postgres service instead of backend service.
**Fix:** Use Railway's variable reference system to link services. Verify variables are on the correct service.

### ✅ railway.toml prevents build confusion
Adding `backend/railway.toml` with explicit nixpacks builder and start command prevented Railway from guessing incorrectly.

## Data

### ✅ _flatten_columns() is always required for yfinance
yfinance sometimes returns MultiIndex columns for single ticker downloads. Always call `_flatten_columns()` after `yf.download()`.

### ✅ Crypto tickers: BTC-USD, SOL-USD format
Standard yfinance format for crypto. Commodities use futures format: `GC=F` (Gold), `SI=F` (Silver).

### ❌ Watchlist vs frontend seeded tickers are separate
Frontend `SEEDED_TICKERS` constant is display-only. Database watchlist must be populated separately via API. Users adding tickers via UI button must hit the API — frontend state alone doesn't persist.
**Fix:** On app load, seed missing tickers to DB automatically, or make the Add Ticker flow more obvious.

## QA

### ✅ QA spec as living document works well
Separating spec from runner means non-technical stakeholders can read and update tests.

### ❌ Weakening QA tests instead of fixing root cause
When BTC-USD/SOL-USD weren't in watchlist, tests were updated to use different tickers instead of fixing the missing data.
**Fix:** QA tests should reflect desired reality. Fix the data/code, not the test.

### ✅ Per-ticker error logging in scheduler
Adding try/except per ticker in the scan loop (instead of one outer try/except) reveals which specific tickers fail without killing the entire scan run. Silent outer exceptions caused data gaps with no log evidence.

### ❌ /api/health is wrong signal for frontend deploy verification
`/api/health` returns 200 as soon as the Python process starts (~30s after push). The static frontend files take ~3 minutes. Always poll the JS bundle hash from the HTML `src=` attribute to confirm a frontend deploy landed.

### ❌ asset-manifest.json unreachable via HTTP
FastAPI catch-all `/{full_path:path}` returns `index.html` for every unmatched path, including `/asset-manifest.json`. Fetching the manifest returns HTML, not JSON. Always extract the JS bundle URL by regex on the HTML `src=` attribute.

### ❌ CSS order cannot reach into nested divs
Moving the add-btn from row 2 to row 1 on mobile required JSX restructuring. Since it was nested inside `header-right > header-actions`, CSS `order` on the outer element couldn't independently reposition it. Fix: make `add-btn` a direct child of `app-header`.
