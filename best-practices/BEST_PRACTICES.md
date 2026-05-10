# Best Practices

Accumulated from real projects. Each entry is a rule that was learned the hard way or validated in production.

---

## Deployments

**Commit the frontend build to git.**
Railway (and similar PaaS platforms) do not reliably run `npm build` at deploy time unless you explicitly configure nixpacks. Committing `backend/static/` ensures what you test locally is what gets deployed. Build hash in the deployed HTML is the ground truth — always verify after push.

**Wait for the new bundle hash before claiming a frontend deploy succeeded.**
`/api/health` returns 200 even during a stale deployment. Parse the JS bundle hash from the HTML `src=` attribute and poll until it changes.

**Delete one-time migration endpoints before the next deploy.**
Admin endpoints for schema migrations, backfills, or data fixes are a security risk if left in production. Remove them in the same PR or in the immediate follow-up commit.

---

## Background Jobs

**Wrap every per-item operation in its own try/except.**
If a scheduler job processes 40 tickers and one fails with an unhandled exception, the remaining 39 should still complete. Never let one bad ticker abort the whole scan.

**Log every write, not just failures.**
`logger.info(f"[scheduler] Wrote scan for {symbol}")` makes it trivial to audit how many tickers succeeded in Railway logs. Count written vs attempted at the end.

**Schedule market-data jobs only on weekdays.**
Use `day_of_week="mon-fri"` in APScheduler CronTrigger. Weekend scans return stale data and consume unnecessary API calls.

---

## Database

**Make every schema change idempotent.**
Use `IF NOT EXISTS` for `ADD COLUMN`, `IF EXISTS` for `DROP CONSTRAINT`. Migration scripts should be safe to run twice.

**Verify columns exist before querying them.**
Use `information_schema.columns` in a migration check. Saves hours of debugging silent failures caused by a column rename or a migration that half-ran.

**Never silently swallow DB errors in a loop.**
`logger.error(..., exc_info=True)` with the full traceback. A silent `except: pass` in a write loop hides the real problem and leaves data gaps.

---

## API Design

**Define all API routes before the catch-all `/{full_path:path}`.**
FastAPI evaluates routes in registration order. The catch-all must be last or it intercepts everything including your API endpoints.

**Return consistent shapes from every endpoint.**
Always include the same top-level keys even when the list is empty: `{"tickers": []}` not `{}`. Frontend code that destructures on the happy path will crash on an unexpected shape.

**Use fallback mock data sparingly and mark it clearly.**
The `_warning` field pattern (return mock data + `_warning: str(exc)`) is useful for initial development but can mask real failures in production. Remove it once the real data path is stable.

---

## Frontend

**CSS `order` requires a flat flex container.**
You cannot CSS-reorder an element that is deeply nested inside a div that is itself a flex child. If mobile layout requires a different visual order, restructure the DOM so the elements to be reordered are direct children of the flex container.

**Test mobile tap behavior with `hasTouch: true` and `tap()` before `fill()`.**
Playwright mobile emulation with `hasTouch: true` requires `tap()` to trigger focus before `fill()`. Without it, autocomplete portals may not position correctly and listbox items may not appear.

**Remove dead sort modes before shipping.**
Unused code paths (like an `a-z` sort mode that was never wired to a UI toggle) create confusion and inflate bundle size. Delete them.

---

## QA

**Parse JS bundle path from HTML, not from asset-manifest.json.**
A FastAPI catch-all route returns HTML for any unmatched path, including `/asset-manifest.json`. Regex the `src=` attribute from the index.html response instead.

**Use `>= N` minimums, not exact counts, for list assertions.**
Watchlists grow. `len(tickers) >= 25` is a stable assertion. `len(tickers) == 37` breaks the next time someone adds a ticker.

**Clear the response cache between fix cycles.**
The QA agent caches GET responses for the duration of a run. When re-running individual tests after a fix, call `_cache.clear()` to force fresh fetches.

---

## Windows Development

**Force UTF-8 output at the top of every CLI script.**
```python
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
```
Windows console defaults to cp1252. Emoji in output causes `UnicodeEncodeError` without this.

**Use PowerShell `Invoke-RestMethod` for quick API testing.**
Parses JSON automatically. For raw response inspection, pipe to `| ConvertTo-Json -Depth 3`.
