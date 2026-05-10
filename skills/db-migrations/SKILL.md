# Skill: Database Migrations (PostgreSQL + psycopg2)

## What this covers
Schema creation, evolution, and data backfills for PostgreSQL databases accessed via raw psycopg2,
without a migration framework (no Alembic, no SQLModel). Patterns learned from the regime-flip-indicator
project running on Railway Postgres.

---

## Connection pattern

```python
# backend/app/db.py
import os
import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()

def get_connection():
    return psycopg2.connect(os.getenv("DATABASE_URL"))
```

`DATABASE_URL` is injected automatically by Railway when a Postgres plugin is attached to the service.
Format: `postgresql://user:password@host:port/dbname`.
psycopg2 accepts both `postgresql://` and `postgres://` schemes directly.

### Context manager behavior — critical distinction

```python
# This is a TRANSACTION context manager, not a connection lifecycle manager.
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT ...")
    # conn is still OPEN here — not closed, not returned to a pool.
    # On __exit__ without exception: commits the transaction.
    # On __exit__ with exception: rolls back the transaction.
```

`with psycopg2.connect(...) as conn:` does **not** close the connection on exit.
It commits or rolls back the current transaction. The connection stays open until
`.close()` is called or the object is garbage-collected. For short-lived FastAPI
request handlers this is fine; for long-running processes, open a connection per
operation and let it be GC'd, or use a connection pool (psycopg2.pool).

---

## Full schema (regime-flip-indicator)

```sql
-- watchlist: tickers to scan
CREATE TABLE IF NOT EXISTS watchlist (
    id         SERIAL PRIMARY KEY,
    symbol     VARCHAR(20)  UNIQUE NOT NULL,
    asset_type VARCHAR(20)  NOT NULL DEFAULT 'equity',
    added_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE
);
-- Note: originally had CHECK (asset_type IN ('equity', 'crypto'))
-- This constraint was dropped when commodity tickers (GC=F, SI=F) were added.
-- See "Dropping a CHECK constraint" below.

-- scans: one row per scan run per ticker
CREATE TABLE IF NOT EXISTS scans (
    id              SERIAL PRIMARY KEY,
    symbol          VARCHAR(20)   NOT NULL,
    daily_regime    VARCHAR(30),
    weekly_regime   VARCHAR(30),
    combined_regime VARCHAR(30),
    rsi_1d          NUMERIC(6,2),
    rsi_1w          NUMERIC(6,2),
    price           NUMERIC(18,6),
    ema200_daily    NUMERIC(18,6),
    stoch_rsi_daily NUMERIC(6,2),
    scanned_at      TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

-- regime_flips: audit log of regime changes
CREATE TABLE IF NOT EXISTS regime_flips (
    id          SERIAL PRIMARY KEY,
    symbol      VARCHAR(20)   NOT NULL,
    prev_regime VARCHAR(30),
    new_regime  VARCHAR(30),
    price       NUMERIC(18,6),
    timestamp   TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
```

Run this once to bootstrap a new environment. Wrap every `CREATE TABLE` in `IF NOT EXISTS`
so it is safe to re-run (idempotent).

---

## Column naming conventions

| Convention | Example | Rule |
|---|---|---|
| Timestamps | `added_at`, `scanned_at`, `timestamp` | Use `_at` suffix for TIMESTAMPTZ columns. `timestamp` alone is a reserved word — avoid it as a column name (it works but causes confusion). |
| Timeframe suffixes | `rsi_1d`, `rsi_1w`, `ema200_daily` | Suffix with `_1d` / `_1w` / `_daily` / `_weekly` to distinguish same metric at different intervals. |
| Boolean flags | `is_active` | Prefix with `is_` for boolean columns. |
| Numeric precision | `NUMERIC(18,6)` for prices, `NUMERIC(6,2)` for RSI | Prices need high precision (crypto can be fractions of a cent). RSI is always 0–100, 2 decimal places is enough. |
| Primary keys | `id SERIAL PRIMARY KEY` | Always include an auto-increment PK even on audit tables. Easier to reference in logs and for future foreign keys. |
| String lengths | `VARCHAR(20)` for symbols, `VARCHAR(30)` for regimes | Size conservatively. A VARCHAR that's too short is catchable at insert time; too long wastes nothing. |

---

## RealDictCursor — returning rows as dicts

```python
from psycopg2.extras import RealDictCursor

with get_connection() as conn:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT symbol, price FROM scans WHERE symbol = %s", ("AAPL",))
        rows = [dict(r) for r in cur.fetchall()]
        # rows = [{"symbol": "AAPL", "price": 198.45}, ...]
```

Without `RealDictCursor`, `fetchall()` returns tuples — column names are lost and positional
access is fragile. Always use `RealDictCursor` for any query returned to the API layer.
The `dict(r)` call converts from `RealDictRow` to a plain dict (needed for JSON serialisation).

---

## Key query patterns

### Latest row per group (DISTINCT ON)

```python
cur.execute("""
    SELECT DISTINCT ON (symbol)
        symbol, daily_regime, weekly_regime, combined_regime,
        rsi_1d, rsi_1w, price, scanned_at
    FROM scans
    ORDER BY symbol, scanned_at DESC
""")
```

`DISTINCT ON (symbol)` is PostgreSQL-specific. It returns exactly one row per `symbol`,
choosing the row that sorts first within each group — combined with `ORDER BY symbol, scanned_at DESC`
this gives the most recent scan for each ticker. Much faster than a correlated subquery on large tables.

### Upsert (INSERT ON CONFLICT)

```python
cur.execute(
    """INSERT INTO watchlist (symbol, asset_type)
       VALUES (%s, %s)
       ON CONFLICT (symbol) DO UPDATE SET is_active = TRUE""",
    (symbol.upper(), asset_type),
)
conn.commit()
```

`ON CONFLICT (symbol)` requires `symbol` to have a UNIQUE constraint (or be the PK).
`DO UPDATE SET is_active = TRUE` re-activates a previously soft-deleted ticker —
a common "soft delete + upsert" pattern.

### Explicit commit after writes

```python
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO scans (...) VALUES (...)", (...))
    conn.commit()   # ← required — psycopg2 does NOT auto-commit by default
```

psycopg2 opens every connection in a transaction. If you don't call `conn.commit()`,
the insert is **silently rolled back** when the connection is garbage-collected.
The `with conn:` context manager commits on clean exit, so you can use either pattern —
but be explicit and consistent. The project uses explicit `.commit()` calls.

### Parameterised INTERVAL (psycopg2 limitation)

```python
# This works but is not ideal — the days value is interpolated into the string
cur.execute(
    "SELECT * FROM regime_flips WHERE timestamp >= NOW() - INTERVAL '%s days'",
    (days,)
)
```

psycopg2 cannot parameterise the INTERVAL literal directly. The `%s` inside the string
is formatted by psycopg2's adapter (not Python's `%`), so this is safe from SQL injection
as long as `days` is an integer. For stricter typing, cast explicitly:

```python
cur.execute(
    "SELECT * FROM regime_flips WHERE timestamp >= NOW() - (%s || ' days')::INTERVAL",
    (str(days),)
)
```

---

## Migration runner pattern

No framework — just a function called once at startup or via a one-time endpoint.
Every statement uses `IF NOT EXISTS` / `IF EXISTS` for idempotency.

```python
def run_migrations():
    with get_connection() as conn:
        with conn.cursor() as cur:

            # Add a column that may not exist yet
            cur.execute("""
                ALTER TABLE scans
                ADD COLUMN IF NOT EXISTS price NUMERIC(18,6)
            """)

            # Add a column with a default (does NOT backfill existing rows)
            cur.execute("""
                ALTER TABLE scans
                ADD COLUMN IF NOT EXISTS ema200_daily NUMERIC(18,6)
            """)

            # Drop a constraint that's now too restrictive
            cur.execute("""
                ALTER TABLE watchlist
                DROP CONSTRAINT IF EXISTS watchlist_asset_type_check
            """)

        conn.commit()
    logger.info("[db] Migrations complete")
```

Call from the FastAPI `lifespan` startup, or from a one-time admin endpoint (see below).

---

## Dropping a CHECK constraint

The watchlist table was created with:
```sql
CONSTRAINT watchlist_asset_type_check CHECK (asset_type IN ('equity', 'crypto'))
```

When commodity tickers (`GC=F` as `'commodity'`) were added, every insert failed with:
```
ERROR: new row for relation "watchlist" violates check constraint "watchlist_asset_type_check"
```

The fix:
```python
cur.execute("""
    ALTER TABLE watchlist
    DROP CONSTRAINT IF EXISTS watchlist_asset_type_check
""")
conn.commit()
```

**Lesson:** Don't use CHECK constraints to enumerate asset types if the list might grow.
Either use a foreign key to a lookup table, or skip the constraint and validate at the
application layer (Pydantic model). CHECK constraints are painful to evolve in production.

---

## One-time migration endpoint pattern

For migrations that need to run against the live Railway database without a deploy pipeline:

```python
# Add to main.py temporarily — DELETE before next commit.
@app.post("/api/admin/migrate-once")
def run_migration_once():
    from app.db import get_connection
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE watchlist DROP CONSTRAINT IF EXISTS watchlist_asset_type_check")
            cur.execute("ALTER TABLE scans ADD COLUMN IF NOT EXISTS price NUMERIC(18,6)")
        conn.commit()
    return {"status": "done"}
```

Trigger with:
```powershell
Invoke-RestMethod -Method POST -Uri "https://your-app.up.railway.app/api/admin/migrate-once"
```

**Rules:**
- Delete the endpoint before the next deploy. Never leave admin endpoints in production.
- Always use `IF EXISTS` / `IF NOT EXISTS` — the endpoint may be called more than once.
- Log what it did: return a detailed dict, not just `{"status": "done"}`.

---

## Schema inspection queries

Use these to verify a migration ran or to debug unexpected failures:

```python
# Check which columns exist on a table
cur.execute("""
    SELECT column_name, data_type, is_nullable, column_default
    FROM information_schema.columns
    WHERE table_name = %s
    ORDER BY ordinal_position
""", ('scans',))
columns = cur.fetchall()

# Check which constraints exist
cur.execute("""
    SELECT constraint_name, constraint_type
    FROM information_schema.table_constraints
    WHERE table_name = %s
""", ('watchlist',))
constraints = cur.fetchall()

# Check if a specific column exists
cur.execute("""
    SELECT 1 FROM information_schema.columns
    WHERE table_name = %s AND column_name = %s
""", ('scans', 'price'))
exists = cur.fetchone() is not None
```

---

## Railway DB gotchas

### DATABASE_URL format
Railway injects `DATABASE_URL` in the format psycopg2 accepts directly:
```
postgresql://postgres:password@host.railway.internal:5432/railway
```
No extra parsing needed — pass it straight to `psycopg2.connect()`.

### Internal vs external hostname
Railway services communicate via internal hostnames (`*.railway.internal`) on the private network.
The external hostname (for connecting from your laptop) is different and shown in the Railway dashboard
under the Postgres plugin → "Connect" tab. The `DATABASE_URL` injected into your service uses the
**internal** hostname — do not use this URL from your local machine.

For local development, use the **external** connection string from the Railway dashboard,
or set up a local Postgres instance and point `DATABASE_URL` at it in your `.env` file.

### Queries run in the Railway dashboard use a separate session
When you run a query in the Railway "Data" tab, it's a different connection from your app.
Changes made via the dashboard are committed immediately (autocommit mode). Changes your app
makes are only visible after `conn.commit()` is called. If you're debugging a failed insert,
query the dashboard tab for the raw table state — it shows committed data only.

### Connection limits
Railway's free/hobby Postgres plan has a low connection limit (typically 10–25).
Each `get_connection()` call opens a new TCP connection. For apps with concurrent requests,
use `psycopg2.pool.ThreadedConnectionPool` to avoid hitting the limit:

```python
from psycopg2 import pool

_pool = None

def get_pool():
    global _pool
    if _pool is None:
        _pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            dsn=os.getenv("DATABASE_URL"),
        )
    return _pool

def get_connection():
    return get_pool().getconn()

def release_connection(conn):
    get_pool().putconn(conn)
```

For low-traffic apps (regime-flip-indicator level), a new connection per request is fine.

---

## Common mistakes

### Forgetting `conn.commit()` after a write
Inserts that appear to succeed (no exception thrown) are silently rolled back if `commit()` is
never called. The symptom: `SELECT` shows no new rows even though the `INSERT` logged success.
Always call `conn.commit()` explicitly after every write block, or use `with conn:` which commits
on clean exit.

### Using the `with conn:` context manager and also calling `commit()`
Calling `conn.commit()` inside a `with conn:` block and then having the context manager commit
again on exit is harmless — the second commit is a no-op on an already-committed transaction.
But it's confusing. Pick one style and stick to it. The regime-flip-indicator project uses
explicit `conn.commit()` calls (not relying on the context manager).

### Adding a column with `DEFAULT` and assuming existing rows are backfilled
```sql
ALTER TABLE scans ADD COLUMN IF NOT EXISTS ema200_daily NUMERIC(18,6) DEFAULT 0;
```
This sets `DEFAULT 0` for **future** inserts only. Existing rows get `NULL` (or `0` only if
PostgreSQL decides to rewrite the table, which it does for non-null defaults in newer versions).
Always run a backfill UPDATE after adding a column with a default if you need existing rows populated:
```sql
UPDATE scans SET ema200_daily = 0 WHERE ema200_daily IS NULL;
```

### Using `%s` in a LIKE pattern without escaping
```python
# Wrong — % in the LIKE value is interpreted as a psycopg2 placeholder
cur.execute("SELECT * FROM scans WHERE symbol LIKE '%s%'", ("AAPL",))

# Correct
cur.execute("SELECT * FROM scans WHERE symbol LIKE %s", ("%AAPL%",))
```

### Querying without `RealDictCursor` and then indexing by name
```python
with conn.cursor() as cur:   # default cursor
    cur.execute("SELECT symbol, price FROM scans")
    row = cur.fetchone()
    print(row["symbol"])     # KeyError — tuples don't support string keys
```
Always use `cursor_factory=RealDictCursor` for any query that flows into API responses or
application logic that uses column names.

### Assuming `DISTINCT ON` works without the right `ORDER BY`
```sql
-- Wrong: DISTINCT ON (symbol) but ORDER BY scanned_at DESC
-- PostgreSQL requires the DISTINCT ON columns to appear first in ORDER BY
SELECT DISTINCT ON (symbol) symbol, price FROM scans ORDER BY scanned_at DESC;
-- ERROR: SELECT DISTINCT ON expressions must match initial ORDER BY expressions

-- Correct
SELECT DISTINCT ON (symbol) symbol, price FROM scans ORDER BY symbol, scanned_at DESC;
```

### Leaving a CHECK constraint on an evolving enum column
See the asset_type incident above. If the set of valid values for a column is likely to grow
(asset types, regime names, status values), either skip the CHECK constraint or use a FK to
a lookup table. A CHECK constraint change requires a schema migration and can block inserts
while the migration runs on a large table.
