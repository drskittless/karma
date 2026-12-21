# A2 Core logic correctness audit (read-only)

Scope: karma/capture/reconcile.py, karma/marking/{scheme,workspace,totals,moderation}.py, karma/export.py, karma/audit.py, karma/scoring/{maths,latex}.py, karma_web/{state,schemes_io,autoscore}.py. No repo file was edited. CONFIRMED = reproduced with a python snippet; SUSPECTED = read from code only.

## Summary table

| # | Sev | Where | Issue | Status |
|---|-----|-------|-------|--------|
| 1 | HIGH | karma/capture/reconcile.py `add()` / `export.py` | Page added after release leaves `released=True`; export only checks the flag, never re-runs `check()` | CONFIRMED |
| 2 | HIGH | karma_web/schemes_io.py `load()`, api.py:705 | Stored `SchemeRow.fingerprint` is never compared on load; "scheme changed after signing" is vacuous across reloads | CONFIRMED by reading (write-only column) |
| 3 | HIGH | karma_web/state.py `load()` | Whole-booklet replay can raise (e.g. `release` replays to ReleaseBlocked if exam/page_count changed, or scheme row changed) and brick the booklet | SUSPECTED |
| 4 | HIGH | karma_web/state.py `load()/PersistentAudit` | Every command reloads the entire global audit table and replays all ops; `_commit` recomputes scheme fingerprint (full JSON+SHA) per replayed op even when audit is muted | CONFIRMED by reading (O(commands x scheme) + O(all audit)) |
| 5 | MEDIUM | totals.py FIRST_ATTEMPTED | "first attempted" = order the examiner first touched an option, not order on paper | CONFIRMED by reading |
| 6 | MEDIUM | karma/scoring/maths.py `parse` | Juxtaposed numbers multiply: `"1 2"` -> 2, `"3 5"` -> 15; raw PP-OCR lines go straight to verify_step, so `"3 5"` EVIDENCES check_result 15 | CONFIRMED |
| 7 | MEDIUM | maths.py `equal`/`expand` | No cost bound on symbolic expansion: `(a+..+g)^12` took 3.4 s for one line; autoscore runs it per line per step | CONFIRMED (timing) |
| 8 | MEDIUM | maths.py `equal` | Correct algebra without cancellation (`(x^2-1)/(x-1) = x+1`) returns NOT_EVIDENCED, not REFER; autoscore turns that into a (teacher-routed) "no_award" | CONFIRMED |
| 9 | MEDIUM | schemes_io.py:28 | `int(s["ticks"])` silently truncates 1.9 -> 1 | CONFIRMED |
| 10 | MEDIUM | scheme.py / schemes_io.py | Duplicate step IDs or option IDs in one option are not rejected; one mark counts twice | CONFIRMED (total 2 ticks from 1 AWARD) |
| 11 | MEDIUM | workspace.py `confirm_blank`, `record_attempt` | Not tied to page evidence, so a rescan does not invalidate a confirmed-blank or attempt link; `remove_stray` never notifies listeners | CONFIRMED (blank_confirmed survives) |
| 12 | MEDIUM | export.py:payload | Marks exported as `str(Fraction)`: `"3/2"` not `"1.5"`; downstream parsers will mis-read | CONFIRMED |
| 13 | MEDIUM | export.py receipt_token | Unkeyed SHA-256 of payload; anyone can forge a "valid" receipt. `signed_by` is any truthy string | CONFIRMED by reading |
| 14 | MEDIUM | workspace.py `_begin` | op_id is global to the workspace: reusing an op_id on a different question/payload returns the old revision and silently does nothing | CONFIRMED |
| 15 | MEDIUM | audit.py verify | Tail truncation undetected (no external head anchor); whole-chain recompute by a DB writer undetected; single-process WRITE_LOCK only | CONFIRMED (truncation) |
| 16 | MEDIUM | reconcile.py `Manifest` use in state.load | `supplements` never populated, so any supplement page is `unknown_supplement`; `expected_pages` 0 releases an empty booklet | CONFIRMED (zero pages) / SUSPECTED (supplements) |
| 17 | LOW | reconcile.py key | `PageRevision.key` omits `supplement_id`; supplement page N rev 1 collides with main page N rev 1; `supersede` revision counter mixes both | SUSPECTED |
| 18 | LOW | reconcile.py `confirmed_blanks` | Keyed by page_no, survives a rescan of that page | SUSPECTED |
| 19 | LOW | totals.py | Cap assertion is vacuous (sum of distinct step ticks <= max by construction); no per-question or paper-level cap, no k-of-n in core (only `groups_over_pick` in the API at signoff) | CONFIRMED by reading |
| 20 | LOW | autoscore `_contradiction` | Only compares lines sharing a symbol; two numeric final answers (42 vs 43) are not caught | SUSPECTED |
| 21 | LOW | autoscore `_choice` regex | A lone line `b`, `(a)`, `d` read as an option letter | SUSPECTED |
| 22 | LOW | moderation.py | ResultHistory is in-memory only, uses wall-clock time, `.current` raises on empty; apparently unused in the web path | SUSPECTED |

## Findings in detail

### 1 HIGH: release not invalidated by a new page (reconcile.py:98, export.py:189)
`BookletCapture.add()` appends to history but only `supersede()` resets `released`. `export()` trusts `capture.released`. Repro: manifest 1 page, add page 1, release, add a second image for page 1 -> `released == True` while `check()` reports `duplicate_page_number`. Export would pass. Fix: `add`/`remove_stray`/`confirm_blank` clear `released` (or `export` and the API call `capture.check()` and require it empty). Also add a regression test.

### 2 HIGH: stored fingerprint never verified (schemes_io.py:53-63, api.py:705)
`load()` rebuilds the scheme from `row.doc` and recomputes the fingerprint at load time (`activate` sets `_fingerprint = self.fingerprint`). `SchemeRow.fingerprint` is written at activation but never read for comparison, so a signed scheme whose JSON was altered in the DB (or by a future endpoint bug) is silently accepted and is still "signed". The edit endpoint guards on draft, but the integrity claim "scheme changed after signing" cannot trigger across processes. Fix: in `load()` compare `s.fingerprint` to `row.fingerprint` for SIGNED rows and raise.

### 3 HIGH: replay can brick a booklet (state.py:418-421)
Replay reads current `Exam.set_id`, `Exam.expected_pages`, `booklet.page_count` and the current scheme row, not the values at command time. Any later change makes a stored command fail: `release` re-runs `check()` and raises ReleaseBlocked; `start_marking` with a changed scheme raises SchemeError. `load()` has no try/except, so every read of that booklet then 500s. Fix: persist a snapshot (scheme fingerprint, manifest) with the start/release op, verify equality, and make replay of already-accepted ops non-fatal (apply the effect, not the guard), or lock exam config once booklets exist.

### 4 HIGH: performance trap (state.py:324-331, 410-423; workspace.py:66-72)
`PersistentAudit.__init__` loads every audit row of every exam; `load()` creates it per request and replays all booklet ops. `_commit` evaluates `self.scheme.fingerprint` (json.dumps of the whole scheme plus sha256) as an argument even when the log is muted, so cost is ops x scheme size per request. `ensure_active_for` also recomputes it. Fix: cache the fingerprint on the Scheme (it is immutable after activation), lazy-load only the audit tail (last hash and seq), snapshot state per booklet.

### 5 MEDIUM: FIRST_ATTEMPTED uses examiner order (totals.py, workspace.py:84-86, 99-100)
`attempted[qid]` is appended when the examiner first records an attempt or step. If the teacher inspects option B first, B is marked and A excluded. The approved rule is first attempted by the student (page order). Fix: take attempt order from evidence (page_no, y position) or require an explicit "attempted first" ruling.

### 6 MEDIUM: implicit multiplication of adjacent numbers (maths.py:100-109)
`_starts_atom` accepts a `num` right after a `num`. `parse("3 5")` gives 15; verify_step("3 5","15") is EVIDENCED. autoscore feeds raw PP-OCR text (autoscore.py:108), where a gap between digits is common. latex.py guards digits across braces but the PP-OCR path does not. Fix: refuse num-num adjacency (Unsupported) unless one is parenthesised.

### 7 MEDIUM: unbounded symbolic expansion (maths.py:189-195)
Limits cap tokens, depth, numeric powers, but not symbolic expansion. `(a+b+c+d+e+f+g)^12` cost 3.4 s; two such factors or eight symbols is minutes of CPU, per line, in a request thread holding WRITE_LOCK-adjacent flows. Fix: cap term count / total degree before expand, run verify_step in a subprocess with a timeout, return REFER on timeout.

### 8 MEDIUM: false NOT_EVIDENCED for valid algebra (maths.py:189-195)
`equal` uses `expand` only. `(x^2-1)/(x-1) = x+1` is judged an invalid transition. Fix: try `sp.simplify`/`cancel` bounded, and map "cannot decide" to REFER, never NOT_EVIDENCED.

### 9 and 10 MEDIUM: scheme loading validation (schemes_io.py:28, scheme.py Question.__post_init__)
`int(1.9)` -> 1 silently; reject non-integers. Duplicate step ids in an option make `compute` read one mark for both steps (confirmed: one AWARD -> 2 ticks of max 2), duplicate option ids make `option()` return the first. Fix: validate uniqueness of step ids per option, option ids per question, ticks int/positive (zero allowed only if documented), tick > 0 in the core constructor, not only in schemes_io.

### 11 MEDIUM: non-step state not invalidated by rescan (workspace.py:106-110, 154-166)
`invalidate_page` removes only StepMarks citing the old page. Blank confirmations, attempt links, referrals, not-counted, adjudication stay. A question confirmed blank stays CONFIRMED_BLANK (0 marks, resolved) after the page is rescanned and now has writing. `remove_stray` (reconcile.py:103) does not call listeners, so marks citing a withdrawn image remain. Fix: record evidence on blank/attempt and invalidate; fire listeners on withdraw.

### 12 and 13 MEDIUM: export format and receipt (export.py:213-219, 224)
Exact Fractions are a strength, but `str(Fraction(3,2))` exports "3/2". Use a decimal string or {"num","den"}. The receipt token is an unkeyed hash: use HMAC with a server secret or a signature; verify `signed_by` against an authorised user in export, not just truthiness.

### 14 MEDIUM: op_id semantics (workspace.py:59-64)
Same op_id on a different command returns the stored revision with no effect and no error. Also page_* commands (page_add, page_supersede, release) carry no op_id, so a client retry duplicates them (state.py:368-378). Fix: store (op_id -> hash of payload), reject mismatches, give every command an op_id.

### 15 MEDIUM: audit chain (audit.py:279-287)
verify() catches edits and reordering but not removal of the last N entries, and the DB writer can recompute the chain. Persist the head hash externally (per export, per day) and include the head in export receipts. Concurrency relies on a process-local RLock; with more than one worker, two writers can both append seq N.

### 16 MEDIUM: manifest (state.py:415)
`Manifest(...)` is built without `supplements`, so a supplement page always yields `unknown_supplement` and release is blocked; and `page_count or expected_pages` can be 0, which lets an empty booklet pass `reconcile` (confirmed). Fix: require expected_pages >= 1 and wire supplements.

### 17 to 22 LOW
See table. 19: `raise AssertionError` for cap in totals.py:373 is dead; real constraints (k-of-n, section caps, rounding, units) live in the API (`groups_over_pick`), not in the core, so the "single implementation of rules" claim in state.py is only partly true. 20: also compare numeric final values across lines. 22: ResultHistory is not part of replay; if used it would diverge (timestamps).

## Replay determinism
Mostly deterministic: ops are ordered by seq, audit muted, Fractions exact, dict insertion order is stable. Divergence risks are inputs outside the command log (findings 3, 11/12 partly), and the global audit counter (new entries use seq = len(all entries), correct only under the single lock). Failed commands are not stored (good); a refused command still flushes its "blocked" audit rows (good). The `repeat` detection (state.py:434) only covers `ws_*`.

## Concurrency (expected_revision)
Per-question revision check is sound within the lock. Holes: page_* commands have no revision check; the lock is per-process; `invalidate_page` bumps question revisions, so a teacher with a stale view correctly gets Conflict (good). Operation.seq uses max+1 with a unique constraint (safe, raises on race).

## SymPy / LaTeX safety
No eval/sympify/parse_expr; hand parser; whitelist walk; limits on chars/tokens/depth/digits/exponent. Not found: code execution or whitelist bypass. The risks are semantic (6, 8) and CPU (7). `check_result`/`check_method` come from the scheme and are parsed without try/except in verify_step (maths.py:226, 236): an unsupported scheme value raises out of autoscore and aborts scoring the whole booklet. Wrap in try -> REFER. Tolerance 1e-20 in `equal` is fine for exact inputs (digits capped at 15).

## Autoscore
Good safeguards: only `award` can be confident, OR/no-check/not-found/duplicate-located all go to teacher, prerequisite confidence chaining, contradiction check, maths token-level confidence gates, never writes a mark. Weak spots: 6 (spaced digits), 20, 21, a struck-out (crossed) answer is invisible to OCR text, and `check_method` empty means any line containing the value (even a restated final answer) evidences every step with that value.

## Duplication / complexity
- `karma_web/state.py` is a thin, valuable adapter; but marking rules also live in api.py (`groups_over_pick`, signoff, publish); the replay design pays off only if those rules move into karma/.
- schemes_io.py (671 lines) is mostly PDF-key heuristics (`_marked_steps`, `_fit_steps`, `_answers_draft`, regex-heavy and brittle) mixed with the 60-line core conversion; split it.
- Scheme lifecycle has three paths (draft/review/sign, activate, `load` re-derivation) where D27 only needs activate.
- `getattr(ws, "not_counted", {})` (totals.py:333) is a leftover compatibility shim.

## What is solid and valuable
- Exact arithmetic: integer ticks plus Fraction tick; no float in marks.
- Totals recomputed server-side from step decisions, with HOLD/missing never treated as zero, and the explicit unresolved states (PENDING/REFERRED) blocking export.
- OR handling refers rather than maximises; adjudication needs a note; not-counted needs a reason.
- Rescan supersede model: revisions never overwritten, listeners invalidate dependent marks, release reset on rescan, reconcile as a pure function with independent checks.
- Command-log replay gives one implementation of the rules and exact reproduction of state; op_id acknowledgement stops double credit on retry.
- Hash-chained audit that persists verbatim and verifies across restarts.
- maths.py: hand-written bounded parser, exact Rational arithmetic, method check on authorised literals, REFER on anything unsupported; latex.py conservative whitelist that refuses ambiguity (digits across braces, raised dot, mixed numbers).
- autoscore never creates a mark and only lets "award" be confident.
