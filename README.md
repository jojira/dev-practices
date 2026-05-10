# dev-practices

A living knowledge base of skills, lessons learned, and best practices accumulated across projects.

## Structure

```
skills/                        # Reusable how-to guides for specific tech patterns
  railway-fastapi-react/       # FastAPI + CRA monorepo deployed to Railway
  db-migrations/               # PostgreSQL schema changes via psycopg2
  yfinance-scanner/            # Market data fetching + regime classification
  qa-agent/                    # Numbered test suite + fix applier pattern

best-practices/                # Cross-cutting rules (learned the hard way)
  BEST_PRACTICES.md
  history/                     # Snapshots of past BEST_PRACTICES.md versions

onboarding/
  NEW_PROJECT.md               # Checklist for spinning up a new project

projects/                      # Per-project retrospectives
  regime-flip-indicator/
  trading-for-dummies/
  herb-drug-checker/
  oracle-ai/

tools/                         # CLI utilities for working with this repo
  coalesce.py                  # Merge all docs into one context blob
  update_skills.py             # Add or edit a skill
  generate_onboarding.py       # Build a project-specific onboarding doc
  validate.py                  # Check repo structure is complete
```

## Quick start

```bash
# Validate everything is in order
python tools/validate.py

# Generate a context doc for a new Claude session on regime-flip-indicator
python tools/generate_onboarding.py \
  --project regime-flip-indicator \
  --skills railway-fastapi-react yfinance-scanner qa-agent \
  --out context.md

# Dump all skills + lessons to stdout (pipe to clipboard)
python tools/coalesce.py | clip
```

## Adding a new skill

```bash
python tools/update_skills.py my-new-skill
# Opens SKILL.md in your editor (or creates from template)
git add skills/my-new-skill/SKILL.md
git commit -m "skill: add my-new-skill"
```

## Adding a lesson learned

Edit `projects/{project-name}/LESSONS_LEARNED.md` directly. Format:

```markdown
## [Category] — Short title
**Problem:** What went wrong.
**Fix:** What resolved it.
**Why it matters:** The underlying principle.
```

## Adding a project

```bash
mkdir projects/my-new-project
cp projects/oracle-ai/LESSONS_LEARNED.md projects/my-new-project/LESSONS_LEARNED.md
# Edit the header
git add projects/my-new-project
git commit -m "project: add my-new-project"
```
