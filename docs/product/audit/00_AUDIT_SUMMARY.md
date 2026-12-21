# 00 — Audit summary (deep swarm, 2026-12-21)

Six read-only audits of `CBSE` @ `5d2113c`. No repo files were edited and no `CLAUDE.md` was read. Detail with file:line evidence is in A1–A6. **CONFIRMED** means the agent reproduced the issue by running code. **SUSPECTED** means it was found by reading only.

## Verdict in one paragraph

The **core is the valuable part**:
- capture reconciliation;
- versioned schemes;
- step-wise marking with exact fractions;
- server-recomputed totals;
- command-replay state;
- a hash-chained audit;
- a strict three-role access model. Server-side enforcement checked out in live tests.

The **ML layer is mostly experiment weight**. About 3,000 lines of layout training, theory NLI, TrOCR and bake-off harness are not wired into the app. The one wired maths reader (PP-OCRv5 + TexTeller) is too slow: about 600 s per 32-page booklet against a 45 s target. It is also not accurate enough: precision 0.85 against a 0.97 target. It was evaluated only on public data, not CBSE scans.

There are a handful of **real correctness bugs** in the marking core, and **three HIGH security issues**. All three relate to the optional Claude vision marker and the demo passwords.

## What is important (keep and invest)

| Area | Why it matters | Where |
|---|---|---|
| Capture reconciliation + rescan supersede | Clerical errors (missing or duplicate pages) are the main failure in manual and OSM evaluation | karma/capture/reconcile.py |
| Versioned scheme + step marks with Fraction ticks | Exact marks; scheme changes are traceable | karma/marking/scheme.py, workspace.py |
| Server recompute of totals | Removes the totalling errors seen in manual verification | karma/marking/totals.py |
| Command-replay state (one rules engine) | Single source of truth and auditability | karma_web/state.py |
| Hash-chained audit | Regulator and RTI defensibility | karma/audit.py |
| Role/assignment enforcement | Confirmed with no IDOR; scanner never sees the key or marks | karma/access.py, api.py |
| Suggest-only AI (never writes marks) | Matches Ofqual's 2026 position; this is the safe positioning | autoscore.py |
| PP-OCRv5 for page lines, Q-number markers, MCQ letters | Cheap (about 1 s/page) and useful for clerical automation | karma_ml/hwr/recognizers.py |

## What is unused / dead weight (A1, A4, A5)

| Item | Class | Size |
|---|---|---|
| karma/jobs.py, capture/ingest.py, capture/registration.py, marking/moderation.py, export.confirm_receipt | DEAD: spec stubs used only by acceptance tests; the real worker is processing.py | ~140 LOC |
| `Gate4` table/model, migration 5f02b72ed917, "gate 4"/"examiner"/"reviewer" text, scheme.py:107 `review()` | LEGACY from before D27 | small |
| karma_ml/layout (training/export) | EXPERIMENT: never run, no model present | ~500 LOC |
| karma_ml/theory + karma/scoring/theory.py | EXPERIMENT: no web caller, weights absent | ~400 LOC |
| TrOCR recogniser, hwr/benchmark.py | EXPERIMENT: superseded | ~300 LOC |
| karma_ml/ocr_bakeoff + ~5 GB of VLM weights in KARMA_DATA | EXPERIMENT: finished evaluation, keep as a tool, not in the app | ~1,600 LOC |
| scoring/shadow.py | Vestigial, replaced by MachineScore (shadow_store is still used) | small |
| scripts/make_hwr_smoke.py, demo_reconcile.py | Obsolete | small |
| graphify-out/ in git | Generated, ~4 MB tracked | — |
| api.ts `newScheme`, `reviewer` field, Documents `reload` | Dead frontend code | tiny |
| 3 backend routes with no UI caller (admin/readers, GET schemes/{sid}, page withdraw) | Unused API | tiny |

## What is incorrectly written / dragged along

### Core logic (A2): 4 HIGH, ~16 MEDIUM
- **HIGH, CONFIRMED:** a page added after release keeps `released=True`. `export()` checks only the flag, so a booklet with a duplicate page can still export.
- **HIGH:** the stored scheme fingerprint is never compared on load, so "scheme changed after signing" is not detected across reloads.
- **HIGH, SUSPECTED:** replay uses the *current* exam, page count and scheme, and `load()` has no error handling. A later config change can brick an existing booklet.
- **HIGH:** every command reloads the full audit table and replays all ops. This is O(n) per request and will not scale.
- **MEDIUM, CONFIRMED:**
  - `"3 5"` parses as 15, so a false EVIDENCED is possible from raw OCR;
  - unbounded symbolic expand (3.4 s case);
  - `(x²−1)/(x−1)=x+1` gives NOT_EVIDENCED, not REFER;
  - `int(1.9)` truncates to 1 in scheme load;
  - duplicate step ids double-count;
  - blank-confirmed survives a rescan;
  - export writes marks as "3/2";
  - an op_id reused on a different command silently no-ops;
  - `expected_pages=0` releases an empty booklet;
  - FIRST_ATTEMPTED uses the order options were touched, not the order on paper.

### Security (A3): 0 CRITICAL, 3 HIGH, 7 MEDIUM, 9 LOW
- **HIGH, CONFIRMED:** with `KARMA_VISION_MARKER=claude`, every uploaded sheet plus the full answer key is sent to the Claude API automatically. The per-exam "authorisation" accepts any text of 5 or more characters.
- **HIGH, CONFIRMED:** the global write lock is held during the Claude call, so all capture and marking writes stall.
- **HIGH:** `set_simple_passwords.py` sets admin/admin-style passwords and writes them in plain text to `demo_users.txt`, which exists in the live data folder.
- **MEDIUM:**
  - no login throttling;
  - sessions survive a password reset;
  - a 589-byte PDF bomb (about 2.5 GB per page render);
  - CSV formula injection;
  - full audit-table read per booklet;
  - no encryption at rest, and the purge keeps a full DB backup;
  - prompt injection via student writing into the vision marker.
- `/api/audit` does not escalate privilege, but `view_audit` is never checked server-side.

### ML (A4)
- Orientation runs 3 full OCR passes per page and never tries 180°.
- Line merging can fuse lines.
- One bad crop kills a booklet's maths stage, which then retries forever.
- There is no inference timeout, and the global lock is held during the 1.19 GB load.
- Confidence is overconfident: at ≥0.98 confidence, only 82% of readings are correct.
- `requirements-ml.txt` is labelled "optional", but the default reader needs torch.
- **Evaluation is not sound yet:**
  - synthetic MathWriting pages, not CBSE scans;
  - possible train/test overlap;
  - gates tuned in-sample on 408 lines;
  - no step-level agreement with adjudicated teacher marks.

### Frontend (A5)
- ExamPage wipes unsaved scheme edits on every 2.5 s poll.
- Admin password entry uses `prompt()`.
- OR questions fall back to option A in MarkingPage and MachineSuggestions.
- A 401 leaves the user looking signed in.
- A health-check failure blanks the dashboard.
- About 25 native dialogs; a11y gaps.

### Tests / docs / hygiene (A6)
- 307 tests pass, but 4 routes are untested (logout, withdraw, not-counted, regions remove).
- purge (permanent delete) has no test.
- Model tests are skipped by default.
- Repo `docs/` is stale: "no git repository", "nothing committed", Gate 4 live, examiner demo users, conflicting test counts, another machine's path.
- There is no README, LICENSE, CI or lockfile.
- About 20 hardcoded `D:/` and `[redacted local machine path]` paths.
- .gitignore lacks `*.db`, `.env`, `.claude/settings.local.json`.

## Throughput and cost reality check (A4 + market research)
- The current maths pipeline takes about 600 s wall time per 32-page booklet on 6 vCPU, about 13× the 45 s target. That is about 1,850–2,560 CPU-seconds, or roughly **₹2–4 per booklet** of compute at an assumed $0.04/vCPU-h (ESTIMATE).
- The Claude vision marker would cost about **USD 1–1.5 per booklet**, roughly ₹85–125 (ESTIMATE). That is as much as the entire manual cost per book (about ₹116), so it cannot be the default path.
- CBSE's 2026 Class 12 OSM vendor price is **₹25.74 per booklet** for the platform and scanning (sourced, see research/02).

## Recommended order (for discussion)
1. Fix the HIGH correctness bugs (release/export, fingerprint, replay robustness) and the vision-marker egress and lock issues. Delete the demo password file.
2. Cut or isolate dead and experimental code. Remove Gate4 and the legacy terms. Untrack graphify-out.
3. Point AI at **clerical automation first**: reconciliation, blank detection, question-number location, totals, MCQ and numeric final answers.
4. Build a real, consented, double-marked CBSE scan set (300–500 pages) before any further model work or accuracy claim.
