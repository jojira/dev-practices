# Skill: Railway + FastAPI + React (CRA)

## What this covers
Deploying a monorepo with a Python/FastAPI backend and a Create React App frontend to Railway.
The frontend is built locally, committed to git, and served as static files directly by FastAPI —
no Node.js required in the Railway build environment.

---

## Repo layout

```
project/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI app — routes, static mount, catch-all
│   │   ├── db.py          # psycopg2 connection + schema helpers
│   │   ├── scanner.py     # business logic
│   │   └── scheduler.py   # APScheduler background jobs
│   ├── static/            # CRA build output — committed to git
│   │   ├── index.html
│   │   ├── asset-manifest.json
│   │   └── static/
│   │       ├── js/main.<hash>.js
│   │       └── css/main.<hash>.css
│   └── railway.toml       # Railway build + start config
├── frontend/
│   ├── src/
│   │   └── App.js
│   └── package.json
└── requirements.txt
```

---

## railway.toml

Lives at `backend/railway.toml` (co-located with the Python app). Railway detects it automatically when the service root is `backend/`.

```toml
[build]
builder = "nixpacks"

[deploy]
startCommand = "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
```

Without this file, Railway still detects Python via `requirements.txt` and starts uvicorn, but the start command may not match your module path. Explicit is safer.

---

## Frontend build configuration

### package.json (frontend/)

```json
{
  "scripts": {
    "build": "cross-env DISABLE_ESLINT_PLUGIN=true BUILD_PATH=../backend/static react-scripts build",
    "start": "react-scripts start"
  },
  "devDependencies": {
    "cross-env": "^10.1.0"
  }
}
```

Key points:
- `BUILD_PATH=../backend/static` — CRA native env var that redirects build output. No custom copy step needed.
- `cross-env` — required on Windows. Without it, `BUILD_PATH=...` syntax fails in PowerShell.
- `DISABLE_ESLINT_PLUGIN=true` — suppresses ESLint warnings that abort the build on strict CRA versions.
- Do NOT set `"homepage"` in package.json. Leave it absent or set to `"/"`. A wrong homepage breaks all asset paths.

### API_URL pattern

```javascript
// frontend/src/App.js
const API_URL = "";  // empty string = same origin as the page
```

Because FastAPI serves both the API and the frontend from the same domain, all fetch calls use relative URLs:

```javascript
const res = await fetch(`${API_URL}/api/tickers`);
// resolves to: https://your-app.up.railway.app/api/tickers
```

This works identically in local dev (port 8000) and production (Railway domain) without any env var switching.

---

## FastAPI static serving — full pattern

```python
# backend/app/main.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os, pathlib, logging
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATIC_DIR = pathlib.Path(__file__).parent.parent / "static"
# __file__ = backend/app/main.py
# parent   = backend/app/
# parent.parent = backend/
# / "static"  = backend/static/  ← where CRA outputs to


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.scheduler import create_scheduler
    scheduler = create_scheduler()
    scheduler.start()
    logger.info("[main] Scheduler started")
    yield
    scheduler.shutdown()
    logger.info("[main] Scheduler stopped")


app = FastAPI(title="My App", lifespan=lifespan)

# CORS — only needed if frontend is ever served from a different origin (local dev)
origins = [os.getenv("FRONTEND_URL", "http://localhost:3000")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── All API routes here ────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/debug-static")
def debug_static():
    return {
        "STATIC_DIR":   str(STATIC_DIR),
        "exists":       STATIC_DIR.exists(),
        "index_exists": (STATIC_DIR / "index.html").exists(),
        "files":        [str(f) for f in STATIC_DIR.iterdir()] if STATIC_DIR.exists() else [],
    }
# ── End API routes ─────────────────────────────────────────────────


# Static asset files (JS, CSS, images) — must come before the catch-all
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR / "static"), name="assets")
    # Mounts backend/static/static/ at URL path /static/
    # CRA puts all assets in a nested /static/ subdirectory


# Catch-all: serve index.html for every other path (React Router / SPA)
# MUST be the very last route registered.
@app.get("/{full_path:path}")
def serve_frontend(full_path: str):
    index = STATIC_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"detail": "Frontend not built yet — run: npm run build"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
```

### Why the catch-all must be last

FastAPI evaluates routes in registration order. `/{full_path:path}` matches every GET request, including `/api/health`. If it is registered before the API routes, every API call returns the React app HTML. Always put it after the `app.mount()` call and all API `@app.get`/`@app.post` decorators.

### The nested `/static/static/` path

CRA outputs to:
```
backend/static/           ← STATIC_DIR
  index.html
  asset-manifest.json
  static/                 ← STATIC_DIR / "static"
    js/main.<hash>.js
    css/main.<hash>.css
```

The `app.mount("/static", StaticFiles(directory=STATIC_DIR / "static"))` maps:
- URL `/static/js/main.abc.js` → file `backend/static/static/js/main.abc.js` ✓

If you mount `directory=STATIC_DIR` instead of `directory=STATIC_DIR / "static"`, the URLs become `/static/static/js/...` which doesn't match the `src=` paths in index.html.

---

## Railway environment variables

| Variable | Source | Purpose |
|---|---|---|
| `DATABASE_URL` | Auto-injected by Railway Postgres plugin | psycopg2 connection string |
| `PORT` | Auto-injected by Railway | uvicorn bind port (always use `$PORT`) |
| `FRONTEND_URL` | Set manually in Railway dashboard | CORS allowed origin (your Railway domain) |

In `requirements.txt`, include:
```
fastapi
uvicorn[standard]
python-dotenv
psycopg2-binary
apscheduler
```

---

## APScheduler integration

```python
# backend/app/scheduler.py
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

def create_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="America/New_York")

    scheduler.add_job(
        run_scan_job,
        trigger=CronTrigger(day_of_week="mon-fri", hour=9, minute=30,
                            timezone="America/New_York"),
        id="morning_scan",
        replace_existing=True,
    )

    scheduler.add_job(
        run_scan_job,
        trigger=CronTrigger(day_of_week="mon-fri", hour=16, minute=30,
                            timezone="America/New_York"),
        id="evening_scan",
        replace_existing=True,
    )

    return scheduler
```

The scheduler runs as a background thread inside the same Railway dyno as FastAPI. No separate worker process is needed. Use `lifespan` (not deprecated `on_event`) to start and stop it cleanly.

Manual trigger endpoint for testing:
```python
import threading

@app.post("/api/scan/run")
def trigger_scan():
    from app.scheduler import run_scan_job
    threading.Thread(target=run_scan_job, daemon=True).start()
    return {"status": "scan started"}
```

---

## Deploy checklist

```
1. Make code changes (backend and/or frontend)

2. If frontend changed:
   cd frontend
   npm run build          # outputs to ../backend/static/
   cd ..

3. Stage everything:
   git add backend/static  # always include the build output
   git add backend/app/    # any backend changes
   git add frontend/src/   # source changes (for history)

4. Commit and push:
   git commit -m "feat: ..."
   git push               # Railway auto-deploys on push to main/master

5. Wait ~3 minutes for Railway to redeploy.

6. Verify:
   curl https://your-app.up.railway.app/api/health
   # Check the JS bundle hash in the HTML matches what you built locally:
   curl -s https://your-app.up.railway.app/ | grep -o 'main\.[a-f0-9]*\.js'
```

---

## Verifying a frontend deploy

Railway's `/api/health` returns 200 even during a stale deployment (the old Python process is still running). The only reliable signal for a completed frontend deploy is the JS bundle hash changing in the HTML:

```python
import requests, re, time

BASE_URL = "https://your-app.up.railway.app"
EXPECTED_HASH = "5c9f28de"   # hash of the bundle you just built

for _ in range(20):
    r = requests.get(BASE_URL + "/", timeout=12)
    m = re.search(r'src="/static/js/main\.([^"]+)\.js"', r.text)
    if m and EXPECTED_HASH in m.group(1):
        print("Deployed!")
        break
    time.sleep(15)
```

The hash is printed in the `npm run build` output and embedded in `backend/static/index.html`.

Do not check `/asset-manifest.json` — the catch-all route returns HTML for that path (see gotchas).

---

## Known gotchas

### catch-all swallows `/asset-manifest.json`
`/{full_path:path}` returns `index.html` for any unmatched path, including `/asset-manifest.json`, `/robots.txt`, and any path your QA script might try to fetch. Always extract the JS bundle URL from the `src=` attribute of the HTML, not from the manifest:

```python
# Correct
m = re.search(r'src="(/static/js/main\.[^"]+\.js)"', html)
js_path = m.group(1)

# Wrong — returns HTML, not JSON
r = requests.get(BASE_URL + "/asset-manifest.json")
```

### Railway redeploy lag (~3 minutes)
After `git push`, Railway queues a new build, installs dependencies, and hot-swaps the process. This takes approximately 3 minutes. Do not assume the new build is live immediately after push.

### Forgetting to commit `backend/static/`
Railway does not run `npm build` at deploy time (unless you add a nixpacks Node.js config). If you forget to `git add backend/static`, Railway deploys with the old bundle.

### `cross-env` required on Windows
`BUILD_PATH=../backend/static react-scripts build` is Unix shell syntax. On Windows (PowerShell), set env vars inline like that fails silently or errors. `cross-env` normalizes this:
```
cross-env BUILD_PATH=../backend/static react-scripts build
```
Add it as a `devDependency`, not a regular dependency.

### CORS in production
When the frontend and backend share the same Railway domain, CORS is not actually needed — they're same-origin. But if you run the React dev server locally (`localhost:3000`) against the Railway backend, CORS is required. Keep `FRONTEND_URL` in Railway env vars pointing to the production domain; `localhost:3000` only applies during local dev.

### Static mount must use `STATIC_DIR / "static"`, not `STATIC_DIR`
See the nested `/static/static/` path explanation above. Mounting the wrong directory causes 404s for all JS/CSS assets.

### `PORT` env var
Railway injects `PORT` automatically. Always bind uvicorn to `$PORT`:
```python
port = int(os.getenv("PORT", 8000))
uvicorn.run(app, host="0.0.0.0", port=port)
```
Hardcoding port 8000 will work locally but may conflict with Railway's proxy.

---

## Debug endpoints (keep in production)

```python
@app.get("/api/health")
def health():
    return {"status": "ok", "message": "App running"}

@app.get("/api/debug-static")
def debug_static():
    return {
        "STATIC_DIR":   str(STATIC_DIR),
        "exists":       STATIC_DIR.exists(),
        "index_exists": (STATIC_DIR / "index.html").exists(),
        "files":        [str(f) for f in STATIC_DIR.iterdir()] if STATIC_DIR.exists() else [],
    }
```

`/api/debug-static` is the fastest way to confirm Railway deployed the right build — it lists the actual files on disk in the running container.

---

## Known working versions

| Component | Version |
|---|---|
| FastAPI | 0.111+ |
| uvicorn | 0.29+ (standard extras for websocket support) |
| python-dotenv | 1.0+ |
| psycopg2-binary | 2.9+ |
| apscheduler | 3.10+ |
| react-scripts (CRA) | 5.0.1 |
| cross-env | 10.1.0 |
| Railway nixpacks | Python detected via `requirements.txt` |
