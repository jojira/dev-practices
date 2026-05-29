# LESSONS_LEARNED.md — health-checkins
Last updated: 2026-05-29

## Architecture Decisions
- Next.js/Vercel considered and rejected in favor of FastAPI/Railway single-service pattern for consistency with dev-practices engine.
- Public URLs use share_token (not integer id) to avoid enumeration.
- source_type added to updates table at schema design phase — saves migration overhead later.
- No uploader authentication in MVP — password protection deferred to later sprint.
- File storage uses Railway volume — keeps everything in one service for MVP simplicity.
- Share tokens use short random strings (e.g. /patient/abc12xy) — readable and shareable.

## Schema Decisions
- share_token added to patients at day one — prevents URL refactor later.
- source_type defaults to 'document' — extensible to photo, note, scan.
- Two indexes defined upfront: timeline retrieval + share token lookup.

## AI Synthesis Guardrails
- Synthesis must flag ambiguous/illegible content rather than hallucinate.
- No prognosis, no treatment recommendations, no medical advice.
- Disclaimer required on all synthesized outputs.

## Open Questions
- Uploader authentication approach (simple password vs. magic link) — deferred.
