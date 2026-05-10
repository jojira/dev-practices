# Lessons Learned — Herb-Drug Checker (Formulens)

## Project type: Next.js 16 (App Router) + TypeScript + Clerk + Vercel + PostgreSQL

---

## Architecture

### ✅ Single source of truth for types
`lib/types/clinical.ts` is the canonical type definitions file, imported everywhere. Zero type redefinition across 40+ files. Enforced in CLAUDE.md. Saves hours of debugging mismatched shapes.

### ✅ Feature flag system via env var
`lib/featureFlags.ts` reads `CLINICAL_DATA_SOURCE` at runtime (`mock|natmed|stockleys|combined`). Activating a live API requires only an env var change — zero code change. Single object `FEATURE_FLAGS` with getter methods.

### ✅ Adapter pattern for clinical data
`lib/clinicalAdapters/types.ts` defines `ClinicalAdapter` interface. `lib/clinicalDataService.ts` is the single entry point — never call adapters directly. "Worst-case severity wins" merge for combined mode. Stubs for NatMed Pro and Stockley's are scaffolded and ready.

### ✅ Clinical safety filter on herb search
Fuse.js fuzzy search treats "Dan Shen" / "Dang Shen" / "Ren Shen" as near-matches (1–2 char edits). In TCM practice these are completely different herbs — a mix-up is a clinical error. `clinicalSafetyFilter()` enforces exact prefix matching on all-but-last word in multi-word queries.

### ✅ Client/server boundary enforcement
`lib/interactionEngine.ts` (imports herb JSON data) is server-only — never imported in client components. Clients call `/api/interactions` POST exclusively. `lib/severityUtils.ts` (colors/icons/labels only) is safe for client import. Zero herb dataset leakage to browser.

### ❌ Large JSON imports crash Turbopack type-checker
`formulaMapExpanded.json` (121 formulas × N herb_ids) generates deep literal union types that crash the Next.js type-checker worker with stack overflow.
**Fix:** Declare explicit module types in `types/json-data.d.ts`. Set `ignoreBuildErrors: true` in `next.config.ts`. Use `npx tsc --noEmit` as the authoritative type-check gate in CI.

### ❌ No centralized z-index system
Multiple "fix: z-index" commits for search dropdowns and drug-drug panel. Values chosen ad-hoc (10003, 10004).
**Fix:** Create a `lib/zIndex.ts` constants file. Portal dropdowns via `createPortal(dropdown, document.body)` still need explicit high values.

---

## Auth (Clerk v7+)

### ✅ All routes public — no route protection needed
`clerkMiddleware()` in `proxy.ts` (Next.js 16 middleware filename). No `authMiddleware` (deprecated). Simplifies the mental model significantly.

### ❌ Next.js 16 middleware file is proxy.ts, not middleware.ts
Creating both `proxy.ts` and `middleware.ts` causes a build error. Look for `ƒ Proxy (Middleware)` in build output — if you see `ƒ middleware` instead, wrong filename.

### ❌ Partner attribution race condition
Clerk webhook (`user.created`) fires before sign-up redirect completes, so `partner_id` not yet in metadata.
**Fix:** Three-layer recovery: (1) webhook reads cookie, (2) redirect page calls `/api/user/set-partner`, (3) home page detects missing attribution and calls fallback API. When auth state spans multiple systems (Clerk, database, cookies), always add explicit recovery logic — never assume ordering.

### ❌ Deprecated Clerk components in v7+
`<SignedIn>`, `<SignedOut>` components are deprecated in Clerk v7+.
**Fix:** Use `<Show when="signed-in">` / `<Show when="signed-out">`. Import from `@clerk/nextjs` only.

---

## API Design

### ✅ Consistent response shape with disclaimer field
Every interaction route returns `{ disclaimer: string, dataFreshness: DataFreshness, ...data }`. 400 on validation failures, never silent errors at the API boundary.

### ❌ RxNorm interaction endpoint retired by NIH
Built drug-drug interaction check against RxNorm, then NIH retired the endpoint. Had to pivot to openFDA drug labels — less structured (plain text snippets, no severity grades).
**Fix:** Never depend on public APIs without SLA for critical clinical features. License a proper API (NatMed Pro / Stockley's) or treat public APIs as supplemental.

### ✅ AbortController for rapid re-queries
Modification toggle (herb exclusions in formula breakdown) fires re-queries rapidly. AbortController cancels superseded requests so only the last selection triggers an API call.

---

## Deployment (Vercel + GitHub Actions)

### ✅ Playwright QA triggered on every Vercel preview
GitHub Actions `deployment_status` webhook fires Playwright tests against each preview URL. Catches regressions before merge. Tests authenticate with `CLERK_TEST_EMAIL` + `CLERK_TEST_PASSWORD` GitHub Secrets.

### ❌ Vercel bypass secret not wired into QA workflow
QA workflow couldn't reach Vercel preview URLs (auth blocked). Required separate `VERCEL_BYPASS_SECRET` secret in GitHub + `extraHTTPHeaders` in `playwright.config.ts`.
**Fix:** Set up bypass secret from day one. Add to `playwright.config.ts`:
```typescript
extraHTTPHeaders: { "x-vercel-protection-bypass": process.env.VERCEL_BYPASS_SECRET ?? "" }
```

### ❌ Duplicate Vercel env keys
Vercel web UI and CLI can get out of sync. Duplicate keys cause silent overrides.
**Fix:** Maintain `.env.local.example` in the repo as the source of truth. Verify via Vercel CLI before debugging config issues.

### ❌ Railway internal URL not reachable from Vercel
Database on Railway uses internal hostname (`.railway.internal`) — unreachable from Vercel's network.
**Fix:** Add both `DATABASE_URL` (internal, for Railway services) and `DATABASE_PUBLIC_URL` (public, for Vercel) from day one.

---

## Testing (Playwright)

### ❌ Playwright autocomplete selectors brittleness
Hardcoded DOM IDs in tests (`#herb-search-listbox`, `#drug-search-listbox`). One component ID rename breaks all tests.
**Fix:** Document the DOM contract explicitly. Consider `data-testid` attributes as a more stable contract surface.

### ❌ Mobile emulation requires tap() before fill()
With `hasTouch: true`, calling `fill()` directly on an input doesn't reliably trigger focus or autocomplete. Always `tap()` first, then `fill()`.

### ❌ Playwright testMatch must be set per project
Without `testMatch`, desktop project runs mobile tests (which use `tap()`) and fails because `hasTouch: false`. Always set per-project `testMatch` patterns.

### ❌ Curly apostrophes in UI text break string assertions
`"You've used all 5 free searches"` — the apostrophe is `'` (curly), not `'` (straight). Use a regex: `/You.ve used all 5 free searches/`.

---

## Data

### ✅ Trust tier system (Gold / Silver / Unresolved)
Gold = NCCAOM verified. Silver = TCMBank research. Unresolved = data gap (amber warning, never hidden). Each tier has distinct UI treatment. Practitioners always know the confidence level of the data.

### ✅ Unresolved herbs shown, not silently dropped
Herb IDs like `"unresolved-xi-jiao"` signal data gaps. Displayed with amber "Data Missing" badge. Excluded from interaction lookup but visible in formula breakdown. Never silently swallow a data gap.

### ✅ Curated vs. generated JSON separation
`herbLibrary.json`, `formulaMap.json` = curated (edit directly). `herbLibraryEnriched.json`, `formulaMapExpanded.json` = generated by ingest script (never edit). Documented in CLAUDE.md. Prevents accidental overwrites.

### ❌ mockInteractions.json is unverified training data
`data_status: "mock_unverified"` — all citations are placeholders. Cannot be upgraded to production without licensed pharmacist review.
**Lesson:** Fixture data is fine for MVP but label it clearly and track the upgrade gate. Do not remove `data_status` flag until clinical review is complete.

---

## Performance

### ❌ Build OOM on large JSON type inference
Deep union type inference from 121-formula JSON caused heap overflow in the build worker.
**Fix:** Pre-compute types via `.d.ts` declarations instead of relying on TypeScript automatic inference.

### ✅ In-memory clinical cache (24h TTL)
`lib/clinicalCache.ts` — keyed by `"{rxcui}:{latin_binomial}"`. Prevents hammering APIs on repeated lookups.
**Limitation:** Single-instance only. Needs Redis for multi-instance Vercel deploy.

### ❌ py-2.5 falls below 44px touch target minimum
iOS and WCAG require 44px minimum touch target. `py-2.5` gives ~40px.
**Fix:** Add `min-h-[44px]` to any button close to the boundary.

---

## Recommendations for next time

1. **Declare explicit types for large JSON imports** — don't let TypeScript infer them; declare in `.d.ts`.
2. **Set up Vercel bypass secret + DATABASE_PUBLIC_URL on day one** — not after first failure.
3. **Document DOM contracts** (`data-testid` or explicit ID list) before writing Playwright tests.
4. **Centralize z-index values** in a constants file before the second dropdown is built.
5. **Never depend on public APIs without SLA** for clinical or critical features.
6. **Three-layer recovery for distributed auth state** — don't assume webhook ordering.
7. **Label mock data with `data_status` from day one** and track the upgrade gate explicitly.
8. **Use `tap()` before `fill()` in all Playwright mobile tests** — mobile emulation quirk.
