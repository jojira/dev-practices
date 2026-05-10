# New Project Onboarding

Use this checklist when spinning up a new project. Adapt as needed — not every item applies to every project.

---

## 1. Repo & Deployment

- [ ] `git init` + initial commit
- [ ] Create Railway project (or equivalent PaaS)
- [ ] Add `DATABASE_URL` to Railway env vars (provisioned automatically if using Railway Postgres)
- [ ] Add `FRONTEND_URL` env var (the production domain, for CORS)
- [ ] Add `PORT` handling in the server entrypoint
- [ ] Confirm Railway auto-deploy on push to `main`
- [ ] Verify first deploy at `/api/health`

## 2. Backend

- [ ] FastAPI app with `lifespan` context manager (not deprecated `on_event`)
- [ ] CORS middleware configured
- [ ] Static file serving wired (if serving a frontend)
- [ ] Catch-all `/{full_path:path}` route registered LAST
- [ ] `requirements.txt` committed
- [ ] `.env` / `load_dotenv()` for local development; never commit `.env`

## 3. Database

- [ ] Schema creation script (idempotent `CREATE TABLE IF NOT EXISTS`)
- [ ] `get_connection()` helper using `DATABASE_URL` env var
- [ ] Initial schema migration run against Railway Postgres
- [ ] Verified via `information_schema.columns` query

## 4. Frontend (if applicable)

- [ ] CRA or Vite project initialized in `frontend/`
- [ ] Build output configured to go to `backend/static/`
- [ ] First build committed to git
- [ ] CORS `FRONTEND_URL` pointed at Railway domain
- [ ] Mobile-first layout (min 44px touch targets, `flex-wrap` for header on mobile)

## 5. Scheduler (if applicable)

- [ ] APScheduler with `BackgroundScheduler` + `CronTrigger`
- [ ] Jobs scoped to `mon-fri` if market-data dependent
- [ ] Per-item try/except in job body (one failure must not abort all items)
- [ ] Startup log confirms scheduler is running

## 6. QA

- [ ] `qa/qa_agent.py` with numbered test suite
- [ ] `qa/apply_fix.py` stub with fix registry
- [ ] `docs/QA_SPEC.md` with spec for each test
- [ ] `qa/requirements.txt` (`requests`)
- [ ] Run `python qa/qa_agent.py` against production — all tests green before first announcement

## 7. Relevant Skills to Review

Check `dev-practices/skills/` for applicable patterns:
- `railway-fastapi-react/` — deployment and static file serving
- `db-migrations/` — schema changes and backfills
- `yfinance-scanner/` — market data fetching (if applicable)
- `qa-agent/` — QA test suite structure

## 8. Project Lessons Learned

After the first production issue, add an entry to:
`dev-practices/projects/{project-name}/LESSONS_LEARNED.md`

---

## Environment variables template

```bash
# .env.local — never commit
DATABASE_URL=postgresql://...
FRONTEND_URL=https://your-app.up.railway.app
PORT=8000
```

## First-day smoke test

```bash
# Health
curl https://your-app.up.railway.app/api/health

# Verify static files served
curl -I https://your-app.up.railway.app/

# Trigger a manual scan (if applicable)
curl -X POST https://your-app.up.railway.app/api/scan/run
```
