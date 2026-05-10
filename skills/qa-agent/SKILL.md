# Skill: QA Agent Pattern

## What this covers
A self-contained Python QA suite that runs numbered tests against a live deployment,
prints structured pass/fail output with fix proposals, and pairs with a fix-applier script
that patches source files, rebuilds, pushes, polls for redeploy, and re-runs the failing
tests. No pytest, no unittest — stdlib + requests only.

Implemented in regime-flip-indicator as `qa/qa_agent.py` + `qa/apply_fix.py`.

---

## File layout

```
qa/
├── qa_agent.py       # test runner   — python qa/qa_agent.py
├── apply_fix.py      # fix applier   — python qa/apply_fix.py T007 T020
└── requirements.txt  # requests only
docs/
└── QA_SPEC.md        # human-readable spec, one section per test
```

---

## QA_SPEC.md format

The spec is documentation, not executable. The agent does not parse it — tests are
defined in Python. The spec exists so a human can read what each test is supposed to do
without reading the code.

```markdown
# QA Spec — My App

## API Tests

### T001 — Health check
- Endpoint: GET /api/health
- Expected: status 200, body contains `"status": "ok"`

### T007 — BTC-USD has valid price data
- Endpoint: GET /api/tickers
- Expected: ticker with symbol `BTC-USD` exists and has price > 1000

## Frontend Tests

### T011 — Frontend loads
- URL: /
- Expected: HTTP 200, response contains `<div id="root">` (CRA shell)

## Data Quality Tests

### T014 — Last scan is recent
- Endpoint: GET /api/tickers
- Expected: at least one ticker has `scanned_at` within the last 48 hours
```

**Test ID numbering convention:**
- `T001`–`T009` — core API correctness
- `T010`–`T012` — endpoint smoke tests and frontend
- `T013`–`T014` — data quality / freshness
- `T015`+ — feature-specific (persistence, specific assets, UI behaviour)

Leave gaps when removing tests — never renumber existing IDs.

---

## qa_agent.py — full structure

### Windows UTF-8 fix (top of file, before any imports that print)

```python
import sys, io

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
```

Windows console defaults to cp1252. Emoji in ANSI output causes `UnicodeEncodeError`.
This must be the first thing in the file — before `import requests` which may print.

### Config

```python
BASE_URL = os.environ.get(
    "RAILWAY_URL",
    "https://your-app.up.railway.app",
).rstrip("/")

TIMEOUT = 20  # seconds per request
```

`RAILWAY_URL` env var lets CI or other environments override the target URL without
editing the file.

### Result class

```python
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"

class Result:
    def __init__(self, test_id: str, name: str, passed: bool, detail: str = ""):
        self.test_id = test_id
        self.name    = name
        self.passed  = passed
        self.detail  = detail

    def __str__(self) -> str:
        icon = f"{GREEN}✅{RESET}" if self.passed else f"{RED}❌{RESET}"
        line = f"  {icon} {self.test_id} — {self.name}"
        if not self.passed and self.detail:
            line += f"\n     {YELLOW}→ {self.detail}{RESET}"
        return line
```

`detail` is only printed on failure — keep it empty string (`""`) on pass. This keeps
successful output compact and makes failures stand out.

### Response cache

```python
_cache: dict = {}

def _get(path: str) -> requests.Response:
    if path not in _cache:
        try:
            _cache[path] = requests.get(BASE_URL + path, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise RuntimeError(f"Request failed for {path}: {exc}") from exc
    return _cache[path]
```

The cache is a module-level dict. All 20 tests share it — `/api/tickers` is fetched once,
not 10 times. `apply_fix.py` clears it before each re-run with `qa_agent._cache.clear()`.

**Do not use `_get` for POST requests or for fresh-verification GETs** (e.g., the watchlist
check after a POST in T015 — use `requests.get()` directly).

### Shared helpers

```python
def _tickers() -> list:
    resp = _get("/api/tickers")
    resp.raise_for_status()
    return resp.json().get("tickers", [])

def _ticker_price(symbol: str) -> float | None:
    try:
        match = next((t for t in _tickers() if t["symbol"] == symbol), None)
        return float(match.get("price", 0)) if match else None
    except Exception:
        return None
```

`_tickers()` is called by ~8 tests — the cache means it only hits the network once.
`_ticker_price()` returns `None` (not 0) when the symbol is missing — this lets callers
distinguish "ticker missing" from "ticker present with price 0".

---

## Test function patterns

### Pattern 1 — Simple endpoint status

```python
def t001_health() -> Result:
    try:
        r = _get("/api/health")
        body = r.json()
        passed = r.status_code == 200 and body.get("status") == "ok"
        detail = "" if passed else f"status={r.status_code}, body={body}"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T001", "Health check", passed, detail)
```

Every test function has the same shape: try/except wrapping everything, `passed` and `detail`
set in both branches, single `return Result(...)` at the end.

### Pattern 2 — List minimum length

```python
def t002_tickers_returns_data() -> Result:
    try:
        tickers = _tickers()
        passed = len(tickers) >= 25
        detail = "" if passed else f"only {len(tickers)} tickers returned, expected ≥ 25"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T002", "Tickers endpoint returns data", passed, detail)
```

Always use `>= N`, never exact counts. The watchlist grows; an exact count breaks the
next time a ticker is added.

### Pattern 3 — Field presence across all items

```python
def t003_combined_regime_present() -> Result:
    try:
        tickers = _tickers()
        bad = [t["symbol"] for t in tickers if not t.get("combined_regime")]
        passed = len(bad) == 0
        detail = "" if passed else f"missing combined_regime: {bad[:10]}"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T003", "Every ticker has a combined_regime", passed, detail)
```

Collect the offending symbols into `bad`, slice to `[:10]` in the detail to avoid
wall-of-text output for widespread failures.

### Pattern 4 — Range validation across all items

```python
def t005_rsi_range() -> Result:
    try:
        tickers = _tickers()
        bad = []
        for t in tickers:
            for field in ("rsi_1d", "rsi_1w"):
                v = t.get(field)
                if v is not None and not (0 <= float(v) <= 100):
                    bad.append(f"{t['symbol']}.{field}={v}")
        passed = len(bad) == 0
        detail = "" if passed else f"out-of-range RSI: {bad[:10]}"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T005", "RSI values are in valid range", passed, detail)
```

Skip `None` values (`if v is not None`) — a missing field is caught by a different test
(T003-style presence check). Range tests should only flag values that are present but wrong.

### Pattern 5 — Specific ticker with price threshold

```python
def t007_btc_price() -> Result:
    price = _ticker_price("BTC-USD")
    if price is None:
        return Result("T007", "BTC-USD has valid price data", False,
                      "BTC-USD not found in tickers")
    passed = price > 1000
    detail = "" if passed else f"price is {price}, expected > 1000"
    return Result("T007", "BTC-USD has valid price data", passed, detail)
```

Early return on `None` with a distinct message ("not found" vs "price too low") makes
failures easier to diagnose. The price threshold is intentionally loose — `> 1000` not
`> 90000`. The test verifies data integrity, not market conditions.

### Pattern 6 — POST then fresh GET verification (T015)

```python
def t015_add_ticker_persists() -> Result:
    try:
        # POST — do not use _get cache
        r = requests.post(
            BASE_URL + "/api/watchlist",
            json={"symbol": "TEST-QA", "asset_type": "equity"},
            timeout=TIMEOUT,
        )
        body = r.json()
        if r.status_code != 200 or not body.get("added"):
            return Result("T015", "Add Ticker via API persists to database", False,
                          f"POST failed: status={r.status_code}, body={body}")
        # Fresh GET — bypass _cache deliberately
        wl_r = requests.get(BASE_URL + "/api/watchlist", timeout=TIMEOUT)
        symbols = [w["symbol"] for w in wl_r.json().get("watchlist", [])]
        passed = "TEST-QA" in symbols
        detail = "" if passed else "TEST-QA not found in GET /api/watchlist after POST"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T015", "Add Ticker via API persists to database", passed, detail)
```

Use `requests.post()` and `requests.get()` directly — never `_get()` — for write-then-read
verification. The cache would return a stale pre-POST response for the GET.

### Pattern 7 — Timestamp freshness

```python
def t014_scan_is_recent() -> Result:
    try:
        tickers = _tickers()
        now = datetime.now(timezone.utc)
        recent = []
        for t in tickers:
            ts = t.get("scanned_at")
            if ts:
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if (now - dt).total_seconds() / 3600 <= 48:
                        recent.append(t["symbol"])
                except ValueError:
                    pass
        passed = len(recent) > 0
        detail = "" if passed else "no ticker has scanned_at within the last 48 hours"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T014", "Last scan is recent", passed, detail)
```

`ts.replace("Z", "+00:00")` normalises the ISO 8601 format before `fromisoformat()` —
Python < 3.11 does not parse the `Z` suffix. The inner `try/except ValueError` skips
unparseable timestamps without failing the whole test.

### Pattern 8 — JS bundle content check (T020)

```python
def t020_no_az_sort_mode() -> Result:
    try:
        r = _get("/")
        # Extract bundle path from HTML src= attribute — NOT from asset-manifest.json
        src_match = re.search(r'src="(/static/js/main\.[^"]+\.js)"', r.text)
        if not src_match:
            return Result("T020", "No A-Z sort mode in frontend", False,
                          "could not find main JS bundle src in HTML")
        js_path = src_match.group(1)
        js_r = requests.get(BASE_URL + js_path, timeout=TIMEOUT)  # fresh fetch, not cached
        has_az = ('"a-z"' in js_r.text or "'a-z'" in js_r.text or "A → Z" in js_r.text)
        passed = not has_az
        detail = "" if passed else "JS bundle still contains A → Z / a-z sort mode"
    except Exception as exc:
        passed, detail = False, str(exc)
    return Result("T020", "No A-Z sort mode in frontend", passed, detail)
```

Always extract the JS path from the HTML `src=` attribute with a regex. Do not fetch
`/asset-manifest.json` — a FastAPI catch-all route (`/{full_path:path}`) returns the
index HTML for that path, not JSON.

---

## FIX_PROPOSALS and ALL_TESTS

```python
FIX_PROPOSALS: dict[str, str] = {
    "T007": (
        "BTC-USD price is 0 or missing. Trigger a scan:\n"
        "     curl -X POST " + BASE_URL + "/api/scan/run"
    ),
    "T020": (
        "Frontend bundle still contains a-z sort mode.\n"
        "     Apply with: python qa/apply_fix.py T020"
    ),
}

ALL_TESTS = [
    t001_health, t002_tickers_returns_data, ...
]
```

`FIX_PROPOSALS` is keyed by test ID. Printed immediately after a failure — no API call,
just a string lookup. Tests without a known fix simply don't appear in the dict.

`ALL_TESTS` is a plain list of function references in the order they run. Registering a
new test is: write the function, append it to `ALL_TESTS`. Nothing else.

### Runner loop

```python
def main() -> None:
    results: list[Result] = []
    failures: list[Result] = []

    for fn in ALL_TESTS:
        try:
            r = fn()
        except Exception as exc:
            tid = fn.__name__.split("_")[0].upper()
            r = Result(tid, fn.__name__, False, f"unexpected error: {exc}")
        results.append(r)
        print(str(r))
        if not r.passed:
            failures.append(r)
            proposal = FIX_PROPOSALS.get(r.test_id)
            if proposal:
                print(f"     {YELLOW}💡 Proposed fix: {proposal}{RESET}")
            print()
```

The outer `try/except` catches bugs in the test functions themselves (not in the app under
test). `fn.__name__.split("_")[0].upper()` extracts `"T007"` from `"t007_btc_price"`.

---

## apply_fix.py — full structure

### Fix function signature

```python
def fix_remove_az_sort_mode() -> bool:
    """T020 — remove the a-z sort mode from App.js."""
    app_js = FRONTEND_DIR / "src" / "App.js"
    src = app_js.read_text(encoding="utf-8")

    # Idempotency guard — safe to run twice
    if "'a-z'" not in src and '"a-z"' not in src:
        print(f"  {YELLOW}⚠ a-z sort mode already absent — skipping{RESET}")
        return True

    # Patch with regex
    src = re.sub(r",\s*'a-z'", "", src)
    src = re.sub(r",?\s*'a-z':\s*'[^']*'", "", src)
    src = re.sub(
        r"\s*if\s*\(sortMode\s*===\s*['\"]a-z['\"]\)\s*return\s*a\.symbol\.localeCompare\(b\.symbol\);?\n?",
        "\n", src,
    )

    app_js.write_text(src, encoding="utf-8")
    print(f"  {GREEN}✅ Removed a-z sort mode from App.js{RESET}")
    return True
```

Every fix function:
- Returns `bool` (True = success, False = abort)
- Has an idempotency guard at the top (safe to apply twice)
- Prints what it did with ANSI colours
- Uses `re.sub` for source-level patching — never `str.replace` on code (too fragile)

### Fix registry

```python
FIXES: dict[str, tuple[str, callable]] = {
    "T004": ("Zero-price fallback in scanner.py",    fix_flatten_columns_fallback),
    "T007": ("Zero-price fallback in scanner.py (BTC)", fix_flatten_columns_fallback),
    "T008": ("Zero-price fallback in scanner.py (SOL)", fix_flatten_columns_fallback),
    "T020": ("Remove a-z sort mode from App.js",     fix_remove_az_sort_mode),
}
```

Multiple test IDs can share one fix function (T007 and T008 both fix the yfinance
zero-price bug). The runner deduplicates — the same function object is only called once:

```python
applied_fns: set = set()
for tid in test_ids:
    description, fn = FIXES[tid]
    if fn in applied_fns:
        print(f"  ℹ {tid} — fix already applied in this run ({description})")
        continue
    if not fn():
        sys.exit(f"Fix for {tid} failed — aborting")
    applied_fns.add(fn)
```

### Build, commit, push

```python
def build_frontend() -> bool:
    result = subprocess.run(
        ["npm", "run", "build"],
        cwd=FRONTEND_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"  {RED}Build failed:{RESET}\n{result.stderr[-2000:]}")
        return False
    return True

def commit_and_push(test_ids: list[str]) -> bool:
    msg = f"fix: apply QA fixes for {', '.join(test_ids)}"
    cmds = [["git", "add", "-A"], ["git", "commit", "-m", msg], ["git", "push"]]
    for cmd in cmds:
        r = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            if "nothing to commit" in r.stdout + r.stderr:
                return True   # not an error
            print(r.stderr[-1000:])
            return False
    return True
```

`build_frontend()` is called unconditionally — even for fixes that only modify backend
files. This is safe because the build script is idempotent and fast (~10s).
A more surgical approach would skip the build for backend-only fixes.

### Polling for redeploy — known limitation

```python
def wait_for_redeploy(timeout_s: int = 300, interval_s: int = 15) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = requests.get(BASE_URL + "/api/health", timeout=10)
            if r.status_code == 200 and r.json().get("status") == "ok":
                return True
        except Exception:
            pass
        time.sleep(interval_s)
    return False
```

**This is wrong for frontend deploys.** `/api/health` returns 200 even while Railway is
still serving the old frontend bundle. The Python process restarts faster than the static
files update. The correct approach for frontend changes is to poll the JS bundle hash:

```python
def wait_for_bundle_hash(expected_hash: str, timeout_s: int = 300) -> bool:
    import re
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = requests.get(BASE_URL + "/", timeout=10)
            m = re.search(r'src="/static/js/main\.([^"]+)\.js"', r.text)
            if m and expected_hash in m.group(1):
                return True
        except Exception:
            pass
        time.sleep(15)
    return False
```

Extract the expected hash from the build output or from `backend/static/index.html`
before pushing. The current `wait_for_redeploy` works for backend-only fixes; for
frontend fixes it returns "up" while still serving stale JS.

### Re-running specific tests

```python
def rerun_tests(test_ids: list[str]) -> None:
    sys.path.insert(0, str(Path(__file__).parent))
    import qa_agent

    fn_map = {"T001": qa_agent.t001_health, "T007": qa_agent.t007_btc_price, ...}

    for tid in test_ids:
        fn = fn_map.get(tid.upper())
        qa_agent._cache.clear()   # ← critical: force fresh network calls
        result = fn()
        print(str(result))
```

`qa_agent._cache.clear()` before each test re-run. Without this, the cached `/api/tickers`
response from the original run is reused — you'd be testing against pre-fix data even after
the deploy completes.

---

## Recursive fix pattern (the full loop)

This is the workflow for running the agent until everything is green:

```
1. python qa/qa_agent.py
   → Produces: "17/20 tests passed. Failing: T007, T016, T020"

2. For each failure:
   a. Read the FIX_PROPOSAL printed in the output
   b. Decide: is this a known fix (apply_fix.py) or a new problem?

3. For known fixes:
   python qa/apply_fix.py T007 T016 T020
   → Applies fixes, builds, commits, pushes, polls redeploy, re-runs T007 T016 T020

4. For unknown failures:
   → Read the detail line ("→ price is 0.0, expected > 1000")
   → Check Railway logs or /api/scan/test/{symbol}
   → Write a new fix function in apply_fix.py
   → Add it to FIXES dict
   → Add the proposal to FIX_PROPOSALS in qa_agent.py
   → Run python qa/apply_fix.py TXXXX

5. Repeat until python qa/qa_agent.py shows N/N passed.
```

**When to pre-apply fixes before running the agent:**
If you know a test will fail because of a code state you can already see (e.g., `a-z` is
in App.js and T020 checks for it), fix it before the first run to save a cycle. Only pre-apply
when the failure is certain — false certainty wastes time if the fix itself has a bug.

---

## Key lessons from building this

### T011 — never assert on dynamic app content in the HTML shell
The test initially checked `'regime' in r.text` — but CRA HTML shells have no app content.
All text is in the JS bundle. The only reliable string to assert in the shell HTML is the
root mount point: `'<div id="root">' in r.text`.

### T012 — asset-manifest.json is unreachable via HTTP
A FastAPI `/{full_path:path}` catch-all returns index.html for any path not matched by an
explicit route — including `/asset-manifest.json`. Fetching the manifest returns HTML, not
JSON, causing a JSON parse error. Fix: regex the `src=` attribute from the index.html response.

The regex: `re.search(r'src="(/static/js/main\.[^"]+\.js)"', r.text)`

### T007/T008/T009 — tests can only pass if the data exists first
Tests asserting `ticker.price > 0` for specific symbols will fail if those symbols are not
in the watchlist, or if no scan has run since they were added. Always: (1) add the symbol
to the watchlist, (2) trigger a scan, (3) then run the test. Include a `scan may not have
run yet` message in the failure detail to make this obvious.

### wait_for_redeploy polls the wrong signal for frontend changes
`/api/health` returns 200 the moment the Python process restarts, which is ~30 seconds
after push. The frontend static files may take another 2 minutes to update. T020 failed in
exactly this way — `wait_for_redeploy` returned success while Railway was still serving the
old bundle. Poll the JS bundle hash for frontend fixes, not the health endpoint.

### apply_fix.py builds the frontend unconditionally
Every fix run triggers `npm run build` and `git add -A`. For backend-only fixes, this
commits an identical frontend build (same hash, no file changes) with a "nothing to commit"
git message. Harmless but slightly noisy. Acceptable trade-off for simplicity.

### The cache is a module-level dict — it persists within a process
`_cache` in `qa_agent.py` is populated on first use and never cleared automatically.
When `apply_fix.py` imports `qa_agent` and calls `rerun_tests()`, it calls `_cache.clear()`
before each individual test to ensure fresh data. If you add a test that modifies server
state (like T015 which POSTs to the watchlist), do not use `_get()` for the verification
GET — use `requests.get()` directly.

---

## requirements.txt

```
requests
```

No other dependencies. All test logic uses stdlib (`re`, `datetime`, `pathlib`, `subprocess`).
`requests` is the only external package.

Install: `pip install -r qa/requirements.txt`
