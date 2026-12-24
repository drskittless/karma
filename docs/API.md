# API

All routes are under `/api`, JSON unless noted, authenticated with `Authorization: Bearer <token>` (except login and health). Permission names come from `karma/access.py`. "Assignment" means teachers and scanners are limited to exams assigned to them (admins always pass). 74 routes plus the SPA fallback `GET /{path:path}` (serves `frontend/dist`, not in the OpenAPI schema; registered last by `karma_web/spa.py` and only when `frontend/dist` exists; paths under `/api` that match no route return 404). FastAPI also exposes unauthenticated `GET /docs`, `GET /docs/oauth2-redirect`, `GET /openapi.json` and `GET /redoc` (listed in `tests/golden/routes.json`, outside the 74).

Router column is the module in `karma_web/routers/` that holds the handler. Closed exams reject writes (`ExamClosed`).

| Method | Path | Router | Permission checked | Assignment |
|---|---|---|---|---|
| POST | `/api/auth/login` | auth | (none; public) | - |
| POST | `/api/auth/logout` | auth | signed in | - |
| GET | `/api/me` | auth | signed in | - |
| GET | `/api/admin/readers` | system | admin role (inline check) | - |
| GET | `/api/health` | system | (none; public) | - |
| GET | `/api/settings` | system | manage_settings | - |
| GET | `/api/audit` | system | admin: none; teacher: review_answers, one assigned booklet only | yes |
| GET | `/api/users` | users | manage_users | - |
| POST | `/api/users` | users | manage_users | - |
| PATCH | `/api[redacted local machine path]` | users | manage_users | - |
| GET | `/api/exams` | exams | signed in (list filtered) | yes |
| POST | `/api/exams` | exams | configure | - |
| GET | `/api/exams/{eid}` | exams | signed in | yes |
| PUT | `/api/exams/{eid}` | exams | configure | - |
| POST | `/api/exams/{eid}/close` | exams | configure | - |
| POST | `/api/exams/{eid}/reopen` | exams | configure | - |
| POST | `/api/exams/{eid}/delete` | exams | configure | - |
| POST | `/api/exams/{eid}/ai` | exams | configure | - |
| GET | `/api/exams/{eid}/assignments` | exams | manage_users | - |
| PUT | `/api/exams/{eid}/assignments` | exams | manage_users | - |
| PUT | `/api/exams/{eid}/review-threshold` | exams | configure | - |
| PUT | `/api/exams/{eid}/reader` | exams | configure | - |
| POST | `/api/exams/{eid}/question-paper` | schemes | upload_reference | - |
| POST | `/api/exams/{eid}/scheme-pdf` | schemes | upload_reference | - |
| GET | `/api/exams/{eid}/scheme-text` | schemes | view_answer_key | yes |
| POST | `/api/exams/{eid}/schemes` | schemes | configure | - |
| GET | `/api/schemes/{sid}` | schemes | view_answer_key | yes |
| PUT | `/api/schemes/{sid}` | schemes | configure | - |
| POST | `/api/schemes/{sid}/activate` | schemes | activate_scheme | - |
| GET | `/api/exams/{eid}/documents` | documents | signed in (scanners: answer sheets only) | yes |
| GET | `/api/documents/{doc_id}` | documents | signed in; view_answer_key for official documents | yes |
| POST | `/api/documents/{doc_id}/process` | documents | capture (answer sheets) or upload_reference | yes |
| GET | `/api/files/{sha}` | documents | view_answer_key for official files; owner exam assignment | yes |
| GET | `/api/booklets` | capture | signed in (list filtered; marks hidden from scanners) | yes |
| POST | `/api/exams/{eid}/booklets` | capture | capture | yes |
| GET | `/api/booklets/{bid}` | capture | signed in | yes |
| PATCH | `/api/booklets/{bid}` | capture | capture | yes |
| POST | `/api/booklets/{bid}/pages/{page_no}/blank` | capture | confirm_blank | yes |
| POST | `/api/booklets/{bid}/pages/{page_no}/rescan` | capture | rescan | yes |
| POST | `/api/booklets/{bid}/pages/{page_no}/withdraw` | capture | capture | yes |
| POST | `/api/booklets/{bid}/pages/{page_no}/rotate` | capture | capture | yes |
| POST | `/api/booklets/{bid}/release` | capture | release | yes |
| POST | `/api/booklets/{bid}/start-marking` | capture | mark | yes |
| POST | `/api/booklets/{bid}/rescan-requests` | capture | request_rescan | yes |
| GET | `/api/rescan-requests` | capture | signed in (list filtered) | yes |
| GET | `/api/booklets/{bid}/workspace` | marking | review_answers | yes |
| POST | `/api/booklets/{bid}/regions` | marking | mark | yes |
| GET | `/api/booklets/{bid}/suggestions` | marking | review_answers | yes |
| POST | `/api/suggestions/{sid}/accept` | marking | mark | yes |
| POST | `/api/suggestions/{sid}/dismiss` | marking | mark | yes |
| POST | `/api/regions/{rid}/remove` | marking | relink | yes |
| POST | `/api/regions/{rid}/transcription` | marking | mark | yes |
| POST | `/api/regions/{rid}/machine-reading` | marking | mark | yes |
| POST | `/api/booklets/{bid}/steps` | marking | mark | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/blank` | marking | mark | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/refer` | marking | refer | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/not-counted` | marking | mark | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/resolve` | marking | adjudicate | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/adjudicate-option` | marking | adjudicate | yes |
| POST | `/api/booklets/{bid}/questions/{qid}/remark` | marking | mark | yes |
| GET | `/api/booklets/{bid}/proposals` | machine | review_answers | yes |
| POST | `/api/booklets/{bid}/ai-evaluate` | machine | initiate_ai | yes |
| POST | `/api/booklets/{bid}/auto-score` | machine | initiate_ai | yes |
| GET | `/api/booklets/{bid}/machine-review` | machine | review_answers | yes |
| POST | `/api/machine-scores/{mid}/decide` | machine | mark | yes |
| POST | `/api/booklets/{bid}/approve-confident` | machine | mark | yes |
| GET | `/api/booklets/{bid}/result` | results | review_answers | yes |
| POST | `/api/booklets/{bid}/signoff` | results | sign_off | yes |
| GET | `/api/booklets/{bid}/report` | results | review_answers | yes |
| GET | `/api/booklets/{bid}/report/download` | results | review_answers (via report) | yes |
| POST | `/api/booklets/{bid}/publish` | results | publish_results | yes |
| POST | `/api/booklets/{bid}/return` | results | publish_results | yes |
| GET | `/api/exams/{eid}/results` | results | view_stats; export_results for csv/xlsx | yes |
| GET | `/api/exams/{eid}/stats` | results | view_stats | yes |

Notes
- `POST /api/booklets/{bid}/regions` takes an optional `view_sha` (64 lowercase hex characters): the page image the screen showed. If the page now shows another one, the answer is 409 and nothing is written. A question whose page turns after its region was drawn, while auto-marking is waiting or running, is referred.
- Auto-marking: region and suggestion-accept requests return once the region is committed. Every workspace response carries `automation.marking`, the sorted question ids waiting or being marked for that booklet (empty after a restart); clients poll the workspace while it is non-empty. `GET /api/health` (`capabilities.auto_marker`) and `GET /api/settings` (`auto_marker`) report `fake` or `real`.
- `/api/sheet-tester` (trial, `review_answers`) exists only when `KARMA_SHEET_TESTER=on`: `GET` state, `POST /sheet`, `GET /pages/{n}/image`, `POST /pages/{n}/turn`, `POST /run`, `POST /cancel`, `DELETE` clear all. Each user sees only their own sheet. It never changes marks.
- `GET /api/admin/readers` (reader diagnostics), `GET /api/schemes/{sid}` and `POST .../pages/{page_no}/withdraw` have no UI caller; they are kept deliberately.
- Machine drafts (`auto-score`, `ai-evaluate`) run only where the exam's AI suggestions setting is on (admin, written authorisation, off by default). `machine-review`, `machine-scores/{mid}/decide` and `approve-confident` also return 409 when the exam's AI is off (`_ai_exam` in `routers/machine.py`); `proposals` returns 403 (`Hidden`) instead.
- Errors: 401 not signed in, 403 permission or assignment, 404 missing, 409 state conflict (closed exam, revision mismatch), 413/415/422 upload and validation, 503 a local reader is unavailable or busy (`ReadingUnavailable`, `karma_web/errors.py`).
