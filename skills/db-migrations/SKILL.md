# Skill: Database Migrations (PostgreSQL + psycopg2)

## What this covers
Schema evolution for PostgreSQL databases accessed via psycopg2, without a migration framework. Patterns for safe column additions, constraint changes, and one-time data backfills.

## Connection pattern
```python
import psycopg2
from psycopg2.extras import RealDictCursor
import os

def get_connection():
    return psycopg2.connect(os.getenv("DATABASE_URL"))
```
Use as a context manager — `with get_connection() as conn:` auto-commits on exit and rolls back on exception.

## Safe column addition
```python
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            ALTER TABLE scans
            ADD COLUMN IF NOT EXISTS price NUMERIC(18,6)
        """)
```
`IF NOT EXISTS` makes this idempotent — safe to run multiple times.

## Dropping a CHECK constraint
```python
cur.execute("""
    ALTER TABLE watchlist
    DROP CONSTRAINT IF EXISTS watchlist_asset_type_check
""")
```
Use when you need to expand the allowed values for a column. Always use `IF EXISTS`.

## Inspecting schema (debugging)
```python
cur.execute("""
    SELECT column_name, data_type, is_nullable, column_default
    FROM information_schema.columns
    WHERE table_name = %s
    ORDER BY ordinal_position
""", ('watchlist',))
```

## One-time migration endpoint pattern
Add a temporary FastAPI endpoint, run it once, then delete it:
```python
@app.post("/api/admin/migrate-once")
def run_migration():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE ...")
    return {"done": True}
```
Delete this endpoint before the next deploy. Never leave admin endpoints in production.

## Backfill pattern
```python
cur.execute("""
    UPDATE scans
    SET price = subquery.close
    FROM (
        SELECT id, close FROM raw_ohlcv WHERE ...
    ) AS subquery
    WHERE scans.id = subquery.id
      AND scans.price IS NULL
""")
```

## Gotchas
- psycopg2 `with conn:` is a transaction, not connection lifecycle — the connection itself stays open.
- `RealDictCursor` returns rows as dicts: `cur.execute(...); rows = [dict(r) for r in cur.fetchall()]`
- Railway's PostgreSQL connection string uses `postgresql://` scheme — psycopg2 accepts this directly.
- Never run `DROP COLUMN` without verifying no code reads that column first.
- Column default values do NOT backfill existing rows — add a backfill UPDATE after ALTER.

## Verifying a migration ran
```python
cur.execute("""
    SELECT column_name FROM information_schema.columns
    WHERE table_name = 'scans' AND column_name = 'price'
""")
exists = cur.fetchone() is not None
```
