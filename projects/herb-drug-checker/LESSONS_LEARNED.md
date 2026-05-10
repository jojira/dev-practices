# Lessons Learned — Herb-Drug Checker (Formulens)

**Stack:** Next.js 16 (App Router) + TypeScript + Clerk + Vercel  
**Domain:** TCM herb-drug interaction checker for licensed practitioners  

---

## Next.js 16 Middleware

**The middleware file is `proxy.ts`, not `middleware.ts`.**
Next.js 16 changed the middleware filename to `proxy.ts`. Creating both `proxy.ts` and `middleware.ts` causes a build error: "Both middleware file './middleware.ts' and proxy file './proxy.ts' are detected." Delete `middleware.ts` — `proxy.ts` is the correct file.

**Build output confirms middleware is active.**
Look for `ƒ Proxy (Middleware)` in the build output. If you see `ƒ middleware` instead, you're using the wrong filename.

---

## Playwright Testing

**Mobile emulation requires `tap()` before `fill()` on touch inputs.**
With `hasTouch: true` (e.g., `devices["iPhone 12"]`), calling `fill()` directly on an input doesn't reliably trigger focus or autocomplete portal positioning. Always `tap()` first, then `fill()`. Without this, listbox items don't appear and tests time out.

**`testMatch` must be set per project to prevent cross-project test bleed.**
Without `testMatch`, Playwright's desktop project runs mobile-specific tests (which use `tap()`) and fails because `hasTouch: false` on desktop. Always set `testMatch: "**/clinical-safety.spec.ts"` on desktop and `testMatch: "**/mobile-ux.spec.ts"` on mobile.

**The soft wall text uses a curly apostrophe (`'`), not a straight one (`'`).**
`You've used all 5 free searches` — the apostrophe is `’`. The Playwright assertion must use a regex that matches either: `/You.ve used all 5 free searches/`.

**Vercel preview deployments have password protection by default.**
All Playwright CI tests return 401 until the `x-vercel-protection-bypass` header is added with the project's bypass secret. Add to `playwright.config.ts`:
```typescript
extraHTTPHeaders: { "x-vercel-protection-bypass": process.env.VERCEL_BYPASS_SECRET ?? "" }
```
Add `VERCEL_BYPASS_SECRET` as a GitHub Actions secret.

---

## Touch Target Sizing

**`py-2.5` (10px top + 10px bottom + text height) can fall below 44px.**
The Reset button used `py-2.5` which gave ~40px total height. iOS and WCAG require 44px minimum. Fix: add `min-h-[44px]` to any button that might be close to the boundary.

---

## Architecture

**`mockInteractions.json` is the only interaction risk source — intentional.**
Real clinical interaction data (NatMed Pro, Stockley's) requires paid licensing and pharmacist review. The mock data has `data_status: "mock_unverified"` on every record. Never remove this flag or import real data without a licensed clinical review.

**`interactionEngine.ts` is server-only.**
It imports large JSON data files at module load time. Importing it from a client component causes a bundle size explosion and may expose data. Use the `/api/interactions` route from client components only.

**`lib/types/clinical.ts` is the single type source of truth.**
`TrustTier`, `SeverityLevel`, and `InteractionEngineResult` must only be defined here. Redefining them in individual files causes silent type drift that TypeScript strict mode won't always catch.
