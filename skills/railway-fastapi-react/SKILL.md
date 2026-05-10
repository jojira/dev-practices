# Skill: Railway + FastAPI + React

## What this covers
Deploying a monorepo with a Python/FastAPI backend and a Create React App frontend to Railway, with the frontend served as static files by FastAPI.

## Repo layout
```
project/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI app, static file mounting, catch-all route
│   │   ├── db.py          # psycopg2 connection, schema helpers
│   │   ├── scanner.py     # business logic
│   │   └── scheduler.py   # APScheduler background jobs
│   └── static/            # CRA build output (committed to git)
├── frontend/
│   ├── src/
│   └── package.json       # "build" outputs to ../backend/static
└── requirements.txt
```

## FastAPI static file serving pattern
```python
STATIC_DIR = pathlib.Path(__file__).parent.parent / "static"

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR / "static"), name="assets")

@app.get("/{full_path:path}")
def serve_frontend(full_path: str):
    index = STATIC_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"detail": "Frontend not built yet. Run: npm run build"}
```

The catch-all `/{full_path:path}` must come LAST — it intercepts any route not matched above it. This means API routes must all be defined before it.

## CORS setup
```python
origins = [os.getenv("FRONTEND_URL", "http://localhost:3000")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```
Set `FRONTEND_URL` in Railway env vars to the production domain.

## Frontend build output path
In `frontend/package.json`:
```json
{
  "homepage": "/",
  "scripts": {
    "build": "react-scripts build && cp -r build/. ../backend/static"
  }
}
```
Or use `BUILD_PATH=../backend/static` env var (CRA supports this).

## Committing the frontend build
Commit `backend/static/` to git. Railway deploys from git — it does not run `npm build` at deploy time unless you add a nixpacks config. Committing the build avoids a Node.js dependency in the Railway build environment.

**Deploy workflow:**
```
npm run build   # outputs to backend/static/
git add backend/static frontend/src/...
git commit -m "feat: ..."
git push        # Railway auto-deploys on push to main
```

## Railway environment variables
- `DATABASE_URL` — PostgreSQL connection string (Railway provides this automatically)
- `FRONTEND_URL` — CORS allowed origin
- `PORT` — Railway injects this; bind with `uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))`

## APScheduler (background jobs)
```python
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = create_scheduler()
    scheduler.start()
    yield
    scheduler.shutdown()
```
Use `lifespan` (not deprecated `on_event`). The scheduler runs in the same Railway dyno as the API.

## Gotchas
- The catch-all route returns HTML for ANY unmatched path — including `/asset-manifest.json`. Parse JS bundle path from the HTML `src=` attribute, not from the manifest.
- Railway redeploys take ~3 minutes after a push. Do not assume the new bundle is live immediately.
- `/{full_path:path}` with `response_class=FileResponse` will not set the right Content-Type for non-HTML requests — keep it returning `FileResponse(index)` only.
- Static file hashes change on every build — T020-style tests that check bundle content must re-fetch after each deploy.

## Known working version
- FastAPI 0.111+, uvicorn, python-dotenv
- CRA (react-scripts 5.x)
- Railway nixpacks (Python detection via requirements.txt)
- psycopg2-binary for PostgreSQL
