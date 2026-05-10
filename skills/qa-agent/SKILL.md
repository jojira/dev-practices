# Skill: QA Agent Pattern

## What this covers
A self-contained Python QA agent that runs a numbered test suite against a live deployment, reports failures with proposed fixes, and integrates with a fix-applier script. No test framework required.

## File structure
```
qa/
├── qa_agent.py       # test runner — python qa/qa_agent.py
├── apply_fix.py      # fix applier — python qa/apply_fix.py T007 T008
├── requirements.txt  # requests only
└── README.md
docs/
└── QA_SPEC.md        # human-readable spec for each test
```

## Result class
```python
class Result:
    def __init__(self, test_id: str, name: str, passed: bool, detail: str = ""):
        self.test_id = test_id
        self.name    = name
        self.passed  = passed
        self.detail  = detail
```

## Response caching
Cache GET responses to avoid redundant API calls across tests that hit the same endpoint:
```python
_cache: dict = {}

def _get(path: str) -> requests.Response:
    if path not in _cache:
        _cache[path] = requests.get(BASE_URL + path, timeout=TIMEOUT)
    return _cache[path]
```
For POST tests (T015-style), use `requests.post()` directly and a fresh `requests.get()` for verification — never the cache.

## Test naming convention
- `T001`–`T009`: API correctness
- `T010`–`T012`: Endpoint smoke tests / frontend
- `T013`–`T014`: Data quality
- `T015`+: Feature-specific (persistence, commodities, sort modes, etc.)

## Fix proposals
```python
FIX_PROPOSALS: dict[str, str] = {
    "T020": "Remove 'a-z' from SORT_MODES in frontend/src/App.js, rebuild, and redeploy.",
}
```
Print on failure. Always include the apply command: `python qa/apply_fix.py T020`.

## apply_fix.py structure
```python
FIXES: dict[str, tuple[str, callable]] = {
    "T020": ("Remove a-z sort mode from App.js", fix_remove_az_sort_mode),
}

def main():
    # 1. Deduplicate fix functions (T007/T008 may share one fn)
    # 2. Apply fixes
    # 3. Build frontend if needed
    # 4. Commit and push
    # 5. Poll Railway until redeployed
    # 6. Re-run only the failing tests
```

## Polling for redeploy
After a push, Railway takes ~3 minutes to redeploy. Poll the JS bundle hash in the HTML:
```python
def wait_for_redeploy(expected_hash: str, timeout_s: int = 300) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = requests.get(BASE_URL + "/", timeout=10)
        m = re.search(r'src="/static/js/main\.([^"]+)\.js"', r.text)
        if m and expected_hash in m.group(1):
            return True
        time.sleep(15)
    return False
```
Do not check `/api/health` alone — it returns 200 even during a stale deployment.

## Windows console fix (emoji output)
```python
import sys, io
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
```
Place at the very top of qa_agent.py, before any imports that might print.

## Test categories by endpoint pattern

| Pattern | What to check |
|---|---|
| GET returns list | length ≥ N, all items have required fields |
| GET returns item | field values in valid range, non-null |
| POST persists | response has `added: true`, fresh GET confirms presence |
| Frontend HTML | status 200, contains `<div id="root">` |
| JS bundle | fetch path from HTML src=, check/reject specific strings |

## Gotchas
- Never assert exact counts — watchlists grow. Use `>= N` minimums.
- JS bundle checks: parse the bundle path from HTML (not from asset-manifest.json — the catch-all API route returns HTML for that path).
- The `_cache` dict persists across the test run. Call `qa_agent._cache.clear()` before re-running individual tests in apply_fix.py.
- T-number gaps are fine — skip numbers when tests are removed rather than renumbering existing ones.
