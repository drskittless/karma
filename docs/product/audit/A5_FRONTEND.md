# A5 Frontend audit (read-only)

Scope: `the local KARMA workspace\CBSE\frontend\src` (node_modules and dist ignored). Backend cross-checked against `karma_web/api.py` and `karma/access.py`. No repo file was edited. Date: 2026-12-21.

## Summary

| # | Check | Result | Count / key refs |
|---|---|---|---|
| 1 | Unused symbols | 4 dead items; 10+ exports used only inside their own file | Dead: `api.ts:200` (newScheme), `Documents.tsx:32` (reload), `api.ts:14` (reviewer), `api.ts:177` (health readers/capabilities) |
| 2 | API client vs backend routes | No broken client path. Four backend routes have no UI caller | `api.py:333`, `:621` (via dead client), `:648`, `:853` |
| 3 | PERMS (auth.tsx) vs PERMISSIONS (access.py) | Identical for all 3 roles (12 / 13 / 4 keys) | 0 differences |
| 4 | Legacy terms and dead routes | 3 user-visible legacy strings; no dead routes | `Marksheet.tsx:54`, `ExamPage.tsx:11`, `EvaluationPanel.tsx:33` |
| 5 | Code quality | 5 large files; 1 data-loss bug; several error-handling and a11y gaps | See section 5 |
| 6 | Flow completeness | No page is a pure stub. Withdraw and manual scheme creation are missing in the UI | See section 6 |

Top findings to fix first:
1. `ExamPage.tsx:33` overwrites unsaved scheme-editor edits on every poll (polls every 2.5 s while documents process, `ExamPage.tsx:38-42`).
2. `UsersPage.tsx:55` collects a new account password through a plain `prompt()`.
3. `MarkingPage.tsx:160` and `MachineSuggestions.tsx:62` accept a suggestion into the first OR option when the option is unknown, so the decision can land on the wrong option.
4. `api.ts:165` clears the token on 401 but `auth.tsx` keeps the user signed in, so the UI stays on screens whose calls now fail.

---

## 1. Unused components, pages, functions, types and exports

Every component and page is imported and rendered. All 12 page components are routed in `main.tsx:25-39`.

Dead code (no caller anywhere in `src`):
- `src/lib/api.ts:200` `api.newScheme` (POST `/exams/{id}/schemes`). Nothing calls it. As a result there is no UI path to create a scheme manually.
- `src/components/Documents.tsx:32` `useDocument()` returns `reload`. Callers (`MarkingPage.tsx:39`, `Documents.tsx:63`) never read it.
- `src/lib/api.ts:14` `SchemeRow.reviewer` is typed but never read. The `"reviewed"` status (`api.ts:14`) only survives as a label (see section 4).
- `src/lib/api.ts:177` `health()` types `readers` and `capabilities`. The UI reads only `machine_reading` (`Dashboard.tsx:25`, `MarkingPage.tsx:40`).

Exported but used only inside their own file (not dead, but the export is unnecessary):
- `src/components/EvaluationPanel.tsx:9` `StepRow`, `:46` `RegionCard`.
- `src/lib/api.ts:51` `DocKind`, `:57` `ReadLine`, `:73` `Discrepancy`, `:87` `QuestionResult`, `:91` `Result`, `:131` `ApiError`, `:171` `opId`.
- `src/lib/mode.ts:8` `demoMode`.

Note: `ApiError` is never used with `instanceof`. Pages cast instead, e.g. `MarkingPage.tsx:46` (`e as Error & { status?: number }`).

## 2. API client vs backend routes

All client paths and HTTP methods in `api.ts` match a route in `karma_web/api.py`. Method mismatches: none. The client always prefixes `/api` (`api.ts:161`, `:257`, `:264`), which matches the route prefixes.

Backend routes with no frontend caller:
- `api.py:333` `GET /api/admin/readers`. Per-reader status is never shown.
- `api.py:648` `GET /api/schemes/{sid}`. `ExamPage` uses the `exam.schemes` list instead.
- `api.py:853` `POST /api/booklets/{bid}/pages/{page_no}/withdraw`. No client method and no UI control. The card "Superseded or withdrawn scans" (`CapturePage.tsx:97`) implies a withdraw action that cannot be done.
- `api.py:621` `POST /api/exams/{eid}/schemes`. Reachable only through the dead `api.newScheme` (`api.ts:200`).

`api.py:1494` (`/{path:path}`) is the SPA fallback, not an API route.

## 3. PERMS (auth.tsx) vs PERMISSIONS (access.py)

Diffed per role. The lists are identical:
- admin: 12 keys in both.
- teacher: 13 keys in both.
- scanner: 4 keys in both.

Drift in use, not in the map:
- `sign_off` is enforced by the server (`api.py:1088`, `need(u, "sign_off")`), but no UI control checks it. Finalise is gated by `mark` (`MarkingPage.tsx:170`, `ReviewPage.tsx:82`).
- `relink` is enforced by the server but never checked in the UI.
- Hard-coded role checks bypass the permission mirror: `Layout.tsx:22` (`user?.role !== "admin"`), `Dashboard.tsx:39` (label only), `CapturePage.tsx:44` (label only).

## 4. Legacy terminology and dead routes

Visible legacy strings:
- `src/components/Marksheet.tsx:54` "Examiner-confirmed answer text" (shown to users on the marksheet).
- `src/pages/ExamPage.tsx:11` `reviewed: "reviewed (legacy)"`, shown as a status chip (`ExamPage.tsx:93`).
- `src/components/EvaluationPanel.tsx:33` renders "by {mark.examiner}". The value is a username; the field name `examiner` (`api.ts:101`, `api.ts:117`) is legacy.

Not found: "moderator", "Gate 4", "reviewer" (except the unused field at `api.ts:14`).

Dead routes: none. Every route in `main.tsx:26-39` is reachable from the nav (`Layout.tsx:7-14`) or from a link (`Dashboard.tsx:166-201`, `ReviewPage.tsx:45`). The `/booklets/:id/review` route only appears when AI suggestions are on (`Dashboard.tsx:199`).

## 5. Code quality

Large files and components:
- `src/pages/MarkingPage.tsx` (229 lines, 14 `useState`, inline handlers, keyboard handler at `:85-94`).
- `src/pages/ExamPage.tsx` (222 lines; `ExamSettings` at `:175-222` is inline).
- `src/pages/Dashboard.tsx` (218 lines; `ExamCard` at `:109-218` holds 7 state hooks, upload, delete and close logic).
- `src/components/EvaluationPanel.tsx` (185 lines; three components in one file).
- `src/lib/api.ts` (274 lines; one object with about 90 methods).

Duplication:
- Finalise logic: `ReviewPage.tsx:24-29` duplicates `MarkingPage.tsx:100-105`. Neither guards against a double submit.
- Reason prompts: `prompt()` with a minimum-length check appears about 12 times (`EvaluationPanel.tsx:62,144,150,152,154`; `Dashboard.tsx:122,132`; `CapturePage.tsx:41,77`; `MarkingPage.tsx:80`; `ResultsPage.tsx:70`; `UsersPage.tsx:55`).
- Polling loops: four copies with hard-coded intervals: `Documents.tsx:29` (2000 ms), `CapturePage.tsx:24` (2500 ms), `Dashboard.tsx:31` (3000 ms), `ExamPage.tsx:40` (2500 ms).
- Auth header and error parsing repeated in `api.ts:159`, `:257`, `:264`.

Error handling and state bugs:
- `ExamPage.tsx:33` data loss: `refresh()` calls `setDraft(s?.doc ?? null)` for the selected scheme on every call. While documents are processing, `refresh` runs every 2.5 s (`ExamPage.tsx:38-42`), so unsaved edits in `SchemeEditor` are reset.
- `ExamPage.tsx:75-76` uses `setTimeout(() => setInfo(...), 0)` to override the message set by `run()` (`:45-46`). This is a workaround for a race, not a fix.
- `api.ts:165` clears the session token on 401, but `auth.tsx:7-28` keeps `user` set. The app stays on signed-in screens with no token and no redirect to login.
- `api.ts:257` and `:264` send `Bearer ${session.token}` even when the token is null.
- `Dashboard.tsx:24` puts `api.health()` inside `Promise.all` with the exams and booklets calls. A health failure blanks the whole dashboard. Health should not gate the dashboard.
- No busy guard (double-submit possible): `ReviewPage.tsx:24-29` (finalise), `MarkingPage.tsx:100-105` (sign-off), `MarkingPage.tsx:155` (rotate), `Documents.tsx:46` (process again), `CapturePage.tsx:92` (rescan upload), `ExamPage.tsx:69-78` (PDF upload has no progress indicator).
- `UsersPage.tsx:24-27` is a read-then-write: it fetches assignments, then PUTs the new list. Two admins editing at once can overwrite each other.
- `MarkingPage.tsx:40` swallows the health error with `.catch(() => {})`.
- `Dashboard.tsx:104` interpolates `b.unresolved`, typed `number | null` (`api.ts:81`), so it can display "null".

Wrong-option risk:
- `MarkingPage.tsx:160` accepts a suggestion with `ws.scheme.questions.find(...)?.options[0].id ?? "A"`. `MachineSuggestions.tsx:62` falls back to `question.options[0].id` when `detail.option_id` is missing. The `Suggestion` type (`api.ts:64-67`) has no `option_id`, so on an OR question the accepted decision can land on option A even when the region is for option B.

Memory:
- `api.ts:259` and `:267` create object URLs that are never revoked.
- `PageImage.tsx:5` holds an unbounded `Map` of promises that is never evicted.

Hard-coded values:
- Polling intervals (above).
- Default review threshold 0.9 at `ExamPage.tsx:209-211` duplicates the server default. The threshold list is hard-coded at `:211`.
- Login usernames assumed equal to role names: `Login.tsx:15`, `:37`.
- Sample values in placeholders: `Dashboard.tsx:82` ("X-MATHS-STD-041-SQP-2025-26"), `Dashboard.tsx:83` ("Class X Mathematics (Standard)"), `Dashboard.tsx:211` ("2611042"), `ExamPage.tsx:216` ("BOARD-AUTH-2027-001").
- No hard-coded hosts or URLs found. `api.ts` uses relative `/api`.

Security note (tradeoff, not a bug): the bearer token is kept in `sessionStorage` (`api.ts:151-155`), so any script running in the page can read it.

Accessibility gaps:
- Native `prompt()`, `confirm()` and `alert()` used for consequential actions (about 25 calls: `EvaluationPanel.tsx`, `Dashboard.tsx`, `ExamPage.tsx`, `CapturePage.tsx`, `MarkingPage.tsx`, `ResultsPage.tsx`, `ReviewPage.tsx`, `UsersPage.tsx`). They are not styled and are hard to test. `UsersPage.tsx:55` collects a password this way, in clear text.
- `role="tab"` without arrow-key navigation or roving `tabindex`: `Login.tsx:36`, `Dashboard.tsx:181`, `MarkingPage.tsx:184`, `RescansPage.tsx:16`.
- Labels not associated with controls: `EvaluationPanel.tsx:180-181` (`RemarkBox`), `EvaluationPanel.tsx:64-65` (`RegionCard` textarea).
- Placeholder-only inputs with no label: `EvaluationPanel.tsx:37`, `ReviewPage.tsx:117`, `CapturePage.tsx:90`, `AuditPage.tsx:15`. The file input at `CapturePage.tsx:91` has no label.
- Interactive elements nested (`<a><button>`), 9 places: `CapturePage.tsx:46`, `Dashboard.tsx:166`, `Dashboard.tsx:198-201`, `RescansPage.tsx:28`, `ResultsPage.tsx:67`, `ReviewPage.tsx:45`.
- Region drawing is pointer-only: `PageViewer.tsx:31-38` and `:62-63`. There is no keyboard route to draw a region.
- `Layout.tsx:43` mobile menu button has no `aria-expanded`.
- `Login.tsx:46` uses `autoFocus` on the password field.
- `Snippet.tsx:21` canvas has `aria-label` but no `role`, and no text alternative.

## 6. Flow completeness (page by page)

| Page | State | Notes |
|---|---|---|
| Login (`Login.tsx`) | Complete | Role tabs have no keyboard arrow navigation (`:36`). |
| Dashboard (`Dashboard.tsx`) | Complete | Health call can blank the dashboard (`:24`). Exam card is 110 lines. |
| Exam setup (`ExamPage.tsx`) | Complete, with a bug | Edit-loss on poll (`:33`). No UI to create a scheme when auto-draft fails (`:98`; `api.newScheme` is dead). |
| Capture (`CapturePage.tsx`) | Complete, partial | Withdraw is backend-only (`api.py:853`); the card at `:97` implies it exists. |
| Marking (`MarkingPage.tsx`) | Complete | Largest file. Suggestion accept uses option A fallback (`:160`). |
| Quick review (`ReviewPage.tsx`) | Complete | Finalise has no busy guard (`:24-29`). |
| Marksheet / report (`ReportPage.tsx`, `Marksheet.tsx`) | Complete | "Examiner-confirmed" label (`Marksheet.tsx:54`). |
| Results (`ResultsPage.tsx`) | Complete | Publish and return use native dialogs (`:69-70`). |
| Rescan requests (`RescansPage.tsx`) | Complete | List plus link only; no inline action. |
| Users (`UsersPage.tsx`) | Complete | Password via `prompt()` (`:55`). Read-then-write assignment race (`:24-27`). |
| Audit (`AuditPage.tsx`) | Complete, read-only | Renders every entry, no pagination (`:22`). |
| Settings (`SettingsPage.tsx`) | Complete, read-only by design | Health `readers` and `capabilities` are not shown anywhere. |

No page is a pure stub. Gaps are missing actions (withdraw, manual scheme creation) and unused backend endpoints (readers, get-scheme).

---

Key references: `frontend/src/lib/api.ts`, `frontend/src/lib/auth.tsx:39-45`, `karma/access.py:22-30`, `karma_web/api.py` (routes at `:314-1494`).
