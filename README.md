# dev-practices

A living best practices engine that synthesizes lessons learned across projects.

## Structure
- `skills/` — reusable skill guides for common patterns
- `projects/` — per-project lessons learned
- `best-practices/` — synthesized best practices (auto-updated)
- `onboarding/` — generated project onboarding checklists
- `tools/` — the coalesce engine

## How to use

### Add lessons from a project
Copy or symlink your project's `docs/LESSONS_LEARNED.md` to `projects/<project-name>/LESSONS_LEARNED.md`

### Run the coalesce engine
```
cd tools
pip install -r requirements.txt
python coalesce.py
```

### Generate onboarding for a new project
```
python tools/generate_onboarding.py --type "fastapi-react-railway"
```

### Validate the full engine
```
python tools/validate.py --projects regime-flip-indicator trading-for-dummies
```

### Check skill alignment
```
python tools/update_skills.py
```

## Auto-trigger
The coalesce engine runs automatically after each QA run in any registered project.
To register a project, add its LESSONS_LEARNED.md to `projects/<name>/LESSONS_LEARNED.md`.
