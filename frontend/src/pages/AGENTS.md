# frontend/src/pages: Route-level frontend pages.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `AuditPage.tsx`, `CapturePage.tsx`, `Dashboard.tsx`, `ExamPage.tsx`, `Login.tsx`, `MarkingPage.tsx`, `ReportPage.tsx`, `RescansPage.tsx`, `ResultsPage.tsx`, `ReviewPage.tsx`, `SettingsPage.tsx`, `SheetTesterPage.tsx`, `TryQuestionPage.tsx`, `UsersPage.tsx`

## Public API
- One page component per file, routed from `main.tsx`.

## Depends on
- `../components/`, `../lib/`.

## Invariants
- Gate controls with `can()`. Scanners never see keys, schemes, marks or results.
- `ExamPage` exposes the admin-only auto-mark opt-in separately from draft suggestions. `MarkingPage` shows active auto-mark evidence, a booklet summary and the referred-question queue; the open question stays in that queue after its flag clears, until the teacher moves on or toggles the filter. While `automation.marking` is non-empty it polls the workspace, dropping any poll that a load or action overtook.
- `ReviewPage` reloads every 2 s while the server says the booklet is being read, and sends the page images it showed with each acceptance.
- Deferred UI findings are in `docs/product/audit/A5_FRONTEND.md`; do not mix unrelated fixes into an issue.

## Test
- `cd frontend; npm test`

## Last verified
- 2026-12-22; owner checked against ownership list.
