# Lessons Learned — Regime Flip Indicator

**Stack:** FastAPI + React (CRA) + PostgreSQL + APScheduler + Railway  
**Domain:** Market regime classification using RSI and EMA signals  

---

## Deployment

**Commit the CRA build to git.**
Railway does not reliably run `npm build` at deploy time. Committing `backend/static/` is required. Learned this when the deployed app showed a blank page — Railway was serving a missing index.html.

**The catch-all route breaks asset-manifest.json.**
`/{full_path:path}` returns HTML for every unmatched path, including `/asset-manifest.json`. The QA agent initially tried to fetch the manifest to get the JS bundle path — it received HTML and crashed. Fix: regex the `src=` attribute from the index.html response directly.

**Railway redeployments take ~3 minutes.**
Do not poll `/api/health` to confirm a frontend update — it returns 200 even from a stale deployment. Poll the JS bundle hash in the HTML instead.

---

## Background Jobs

**Silent exceptions in scan loops caused invisible data gaps.**
The original scheduler swallowed per-ticker DB errors silently. 40 tickers scanned, 30 written — no log evidence of the failures. Fix: wrap each `insert_scan()` in its own try/except with `logger.error(..., exc_info=True)`.

**Dual schedule (9:30 AM + 4:30 PM ET) gives better coverage.**
The initial single 4:30 PM ET job meant the dashboard showed stale data all morning. Adding a 9:30 AM ET job (market open) doubled scan freshness without adding complexity.

---

## Scanner

**Crypto tickers return zero prices via `yf.download()` multi-index mode.**
BTC-USD and SOL-USD failed to show price data because column flattening collapsed the Close column to zeros for some ticker types. Fix: `_safe_download()` with a `yf.Ticker(symbol).history()` fallback when the Close column is all zeros.

**Futures tickers (`GC=F`, `SI=F`) work in yfinance with the same fallback.**
Gold and Silver futures use the front-month contract. The `=F` suffix is valid yfinance syntax. The `_safe_download()` fallback handles them reliably.

---

## Frontend

**CSS `order` cannot reach into nested divs.**
The mobile header restructure required the add-btn to move from row 2 to row 1. Since it was inside `header-right > header-actions`, CSS order on the parent div couldn't move it independently. Fix: restructure JSX so `add-btn` is a direct child of `app-header`, enabling CSS order to work.

**A-Z sort mode was never wired to any UI toggle.**
`SORT_MODES = ['bull-bear', 'bear-bull', 'a-z']` was in the code but `cycleSort()` cycled through all three modes silently. No button or label exposed it to users, and it added bundle size. Removed in T020 cleanup.

---

## QA

**T012 initially used asset-manifest.json — wrong.**
See catch-all route note above. Rewrote T012 to extract the JS path from the HTML src attribute with a regex.

**T011 initially checked for "regime" text in the HTML — wrong.**
CRA shell HTML has no app content — it's all in the JS bundle. The HTML only has `<div id="root">`. Fixed the assertion.

**T007/T008/T009 failed because the symbols weren't in the watchlist.**
Tests checked for BTC-USD, SOL-USD, ADBE — but those tickers hadn't been added to the DB watchlist yet. Always add required tickers and trigger a scan before asserting on price data.

---

## Database

**`asset_type` CHECK constraint blocked commodity tickers.**
The watchlist table had `CHECK (asset_type IN ('equity', 'crypto'))`. Adding `GC=F` as `'commodity'` failed silently. Fix: `DROP CONSTRAINT IF EXISTS watchlist_asset_type_check`.
