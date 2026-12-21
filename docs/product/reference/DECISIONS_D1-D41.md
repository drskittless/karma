# Decisions

| # | Date | Decision | Rationale |
|---|---|---|---|
| D1 | 2026-12-18 | Modular monolith (FastAPI, PostgreSQL, React/TS) as the target stack | CLAUDE.md and report p.10 |
| D2 | 2026-12-18 | First slice is pure-Python domain logic with in-memory stores and synthetic fixtures; persistence comes later (T014) | Tests the reconciliation and totals rules without installs or a DB; matches the "first development task" |
| D3 | 2026-12-18 | Copied CLAUDE.md and Vendoe_Report.pdf into the project root | Claude Code loads CLAUDE.md only from the project; KARMA INIT expects the report at the root. The PDF must stay out of any graph or index. |
| D4 | 2026-12-18 | Data, models and the Python venv live in D:\KARMA_DATA and D:\KARMA_ENV, outside OneDrive | Stops OneDrive syncing gigabytes of data; D: has 176 GB free. Code stays in the project folder. |
| D5 | 2026-12-18 | English only. Commercial-licence data only in training; NC/research-only data excluded unless the user decides otherwise | User instruction; report REQ-D1 |
| D6 | 2026-12-18 | English all-MiniLM-L6-v2 replaces multilingual MiniLM; nli-deberta-v3-xsmall chosen as the verifier | English-only scope; smaller and faster on CPU; both Apache-2.0 (checked via the HF API) |
| D7 | 2026-12-18 | Graphify (graphifyy 0.9.131) in D:\KARMA_ENV; use code-only `graphify update`, no LLM extraction | User asked for a graph to save tokens; CLAUDE.md forbids external extraction |
| D8 | 2026-12-18 | OR questions default to REFER when both options are attempted; FIRST_ATTEMPTED is available only if the authority approves it | Report: never silently maximise. CBSE rule unconfirmed (open question 8) |
| D9 | 2026-12-18 | Workspace writes carry an op_id and the question revision the examiner saw | Gives idempotent replay after interruption and conflict detection without locks |
| D10 | 2026-12-18 | No generative RAG. Maths: SymPy step checks against the signed scheme; theory: MiniLM retrieval + NLI verifier | User choice; report p.4–5: reproducible, auditable, CPU-only, no hallucinated steps |
| D11 | 2026-12-18 | The maths parser refuses multi-letter words (e.g. `eval`, `xy`) and sends them to an examiner | Security (AT-21) and no guessing; `xy` meaning x·y gets examiner review instead |
| D12 | 2026-12-18 | Layout trainer: SSDLite with configurable size, AdamW lr 1e-3 with warm-up + cosine, data streamed 32 rows at a time, 2 workers | The first run ran out of memory when loading whole row groups (Windows commit limit) |
| D13 | 2026-12-18 | Theory verifier checks each candidate sentence alone and with its neighbours | Merged context hid a supporting sentence next to a contradicting one (test caught it) |
| D14 | 2026-12-18 | Layout model ships as FP32 ONNX, not INT8 | Measured on 500 val pages: INT8 mAP 0.134 vs FP32 0.170 (−21%), same speed (11.7 vs 11.9 ms). Report p.9 rule |
| D15 | 2026-12-18 | Fine-tune at 512 px for 2 epochs from 320 px epoch 6, lr 5e-4 (user choice) | 320 px levelled off at mAP 0.162; Formula AP 0. Higher resolution targets small regions |
| D16 | 2026-12-19 | Train on balanced DocLayNet shards 0,1 (financial) + 9,10,11 (scientific), 14 (tenders/laws), 16 (laws), 20 (manuals), 24 (patents); fine-tune 3 epochs from 320 px epoch 6 (user choice) | **Mistake corrected:** the first subset (shards 0–5) was financial reports only, with 1 Formula box in 14,358 pages vs 1,894 in val, so Formula AP was 0. Shards are sorted by doc_category (parquet footer stats). Always check class balance before subsetting |
| D17 | 2026-12-19 | Training drops incomplete final batches (drop_last) and skips batches under 2 images | The balanced run crashed at the end of epoch 1: one worker produced a 1-image batch and BatchNorm cannot train on it. Checked with a 2-epoch mini run |

## D18 — Representative layout validation; balanced model adopted (2026-12-19)
- **Finding:** the unshuffled val loader took the first 500 rows per worker. DocLayNet parquet is sorted by doc_category, so the 1000-image subset was 996 financial + 4 scientific pages. Every earlier mAP (incl. 0.162) was financial-only.
- **Fix:** `DocLayNet` takes every k-th row per row group when unshuffled with a limit (k = total // limit). The sample is the same for any worker count (`karma_ml/layout/train_doclaynet.py`).
- **Re-scored on 1,086 pages:** ssdlite320/epoch6 0.143; ssdlite320_bal/epoch3 **0.170** (Formula 0.099, Title 0.084, Caption 0.131); ssdlite320_all/epoch2 (lr 1e-4) 0.157.
- **Adopted:** ssdlite320_bal/epoch3 → ONNX FP32 (0.175 mAP, 12.5 ms/page, 14.9 MB). INT8 rejected again (0.136, no speed-up).
- **D18 addendum (14:46):** ssdlite320_bal2 (bal/epoch3 + 3 epochs at lr 2.5e-4) reached 0.171 (+0.001, mAP50 −0.011). Not adopted; 320 px on this data has plateaued.

## D19 — Theory credit needs a well-formed statement (2026-12-19)
- **Problem:** seed case r4 ("Temperature evaporation water faster rise heat.") got NLI entailment 0.98 and was proposed for credit: a keyword list was rewarded.
- **Fix:** `karma/scoring/theory.py` `well_formed()`. A span must have ≥3 words and at least one closed-class word (article, auxiliary, pronoun, preposition, subordinator; and/or/but excluded) to be the basis for credit. If only non-well-formed text entails the point, the verdict is INSUFFICIENT, 0 ticks, with the flag "not a well-formed statement… examiner to judge". The examiner sees the evidence and entailment score. Contradiction handling is unchanged.
- **Measured:** seed set 6/6 in both FP32 and INT8 (was 5/6). Tests: 48 passed, 1 skipped; 49 passed with KARMA_RUN_MODELS=1.
- **Known limit:** terse but genuine answers with no function word (e.g. "Heat speeds evaporation.") are referred, not credited. This errs toward review. The seed set has 6 cases only; this is not a general accuracy figure.

## D20 — Handwriting recognisers: benchmark PP-OCRv5 and TrOCR (2026-12-19, user choice)
- **Candidates:** PaddlePaddle PP-OCRv5 server det+rec, official ONNX (Apache-2.0). microsoft/trocr-base-handwritten (weights MIT; fine-tuned on IAM, a non-commercial dataset). The user accepted TrOCR **for the pilot benchmark only**, an exception to D5; deployment needs a licence review. Rejected: olmOCR 7B (minutes/page on CPU, generative, can invent text); CROHME-trained maths models (non-commercial weights).
- **Code:** `karma_ml/hwr/` — `recognizers.py` (shared PP-OCRv5 detector, so readers are compared on identical lines), `metrics.py` (CER/WER), `benchmark.py`. Readings are raw readings with model confidence, shown to the examiner for confirmation; never marks.
- **Smoke (font-rendered pages, not handwriting):** PP-OCRv5 CER 0.025, 1.4 s/page; TrOCR CER 0.125, 15.6 s/page (maths symbols misread). TrOCR's missing `encoder.pooler` weights are unused in generation.
- **Next:** real accuracy needs 20–30 consented handwritten pages with transcriptions (docs/HANDWRITING_SAMPLES.md).
- **Side effect fixed:** installing transformers downgraded tokenizers 1.0 → 0.23. `karma_ml/theory/onnx_models._tokenizer` now supports both APIs (49/49 tests with real models).

## D21 — Web app: FastAPI + SQLite/Alembic + React, persisted by command replay (2026-12-19, user choices)
- **Choices (user):** React + TS + Vite + Tailwind (Node LTS installed); SQLite now, PostgreSQL later by URL; marking scheme uploaded as the answer key whose text pre-fills a draft (marks never guessed; examiner enters them, independent reviewer, admin signs); examiner draws answer regions (layout model not used on handwriting).
- **Persistence design:** store each accepted command and rebuild state by replaying it through BookletCapture / Workspace / Scheme, so every rule stays in `karma/` and its acceptance tests. Audit entries are stored verbatim and the live chain continues across restarts (verified in tests). One writer at a time (process lock); PostgreSQL + row locking needed for multi-process (T023).
- **Safeguards in the UI/API:** decisions need a drawn region on a current page revision (server derives evidence); hold needs a reason; zero vs blank vs pending shown differently; OR refer-if-both kept; sign-off goes through `export()` (server recompute, unresolved block); rescans make an earlier marksheet stale; machine readings are labelled unconfirmed and never used until the examiner confirms; M12 proposals hidden by ShadowLog until gate 4 with a written reference.
- **Added to core:** `ShadowLog.restore()` (reload stored proposals).
- **Measured:** 15 API/integration tests + 49 core tests pass; 11 frontend tests; live end-to-end run on the server (synthetic BK0001: 4/4, audit chain verified, PP-OCRv5 read the drawn region at model confidence 0.92).

## D22 — OR questions: lead examiner records which option is marked (2026-12-19)
- **Gap found:** with REFER_IF_MULTIPLE, a booklet with both options attempted could never be resolved (resolve_referral only clears manual referrals), so export stayed blocked.
- **Fix:** `Workspace.adjudicate_option(op_id, qid, option_id, lead, expected_revision, note)` — moderator/lead only (`adjudicate`), note required, option must have been attempted; totals then mark that option and list the others as excluded. Never chosen by comparing scores. Test: `test_at10b_lead_rules_or_option_with_note_never_by_score` + API test.

## D23 — Real topper sheet: local demo scope; auto page orientation (2026-12-19)
- User supplied a real handwritten CBSE Maths Basic answer sheet (45 pp). Scope chosen by user: **local demo only** — stored under D:\KARMA_DATA (outside repo), used for demo and reading measurement, **no training**, never published or committed, excluded from graphify.
- Matched paper: 2024 Maths Basic **430/4/3** (QP contains 1314, 561, 8x²+14x+3, 2x²+2x+9, 306; MS contains 2.1856, S7=91, 561). Examiner to confirm.
- Orientation: auto-detect per page by trying 0/90/270° and keeping the angle with the highest mean reader confidence; original scan kept, rotated copy is a derived working image (user choice, Recommended).

## D24 — PDF-driven operation, Demo Mode separation, teacher uploads (2026-12-19)
- Every upload becomes a `documents` record with a doc ID; reports and CSV cite the booklet, question paper and answer key doc IDs and SHA-256.
- Examiners (teachers) may upload the question paper and answer key (`upload_reference`); scheme authoring/signing stays with admin + independent reviewer.
- Synthetic exams are flagged `is_demo` and shown only in Demo Mode (existing rows migrated to demo).
- Question mapping = suggestions from question numbers in the raw reading; never applied without examiner acceptance. Layout detector not used on booklets (unvalidated).
- Measured on the user's topper sheet (45 pp, 150 dpi, CPU): 164 s processing in total (median 3.7 s/page); 44/45 pages oriented correctly by inspection — page 7 (an upside-down 'P.T.O.' page) was wrong; question-number suggestions found only 1 correct answer start (Q21) and 2 false ones (rough work), so examiners draw most regions.

## D25 — Gate 4 rollback and suggestion display (2026-12-19)
- `POST /api/gate4/revoke` (admin, reason required) switches gate 4 off; revocation is stored on the gate4 row (who, why, when) and audited (`gate4_revoked`). Gate 4 is open only while the latest authorisation is unrevoked; re-authorising needs a new written reference.
- The marking panel shows M12 step suggestions (suggests award / no award / no suggestion, reason, line used, model version) only while gate 4 is open; otherwise it does not request them. Suggestions never change marks.
- Not tested on the live database on purpose: authorising there would create a gate 4 record without a real written authorisation. Covered by tests (API revoke/re-authorise, UI hidden/visible).

## D26 — Closing an exam is a reversible archive (2026-12-19)
- Admin "Close exam" (reason required) makes the exam read-only: uploads, scheme drafts, booklet commands, transcriptions, machine reading, region removal and sign-off return 409. Nothing is deleted (audit and results kept); "Reopen exam" with a reason restores it. No hard delete, to keep the audit trail intact.

## D27 — Three roles, single-admin scheme activation, Gate 4 removed (2026-12-19)
- Roles are exactly admin, teacher, scanner. Examiner → teacher; moderator → teacher (flagged for admin check); no account is ever made admin by migration.
- The independent-reviewer step is removed: one admin activates a draft scheme once validation passes (complete steps, core rules, total = exam maximum marks when set). Supersedes the review/sign part of earlier decisions.
- The global Gate 4 is removed (UI, endpoints, health). AI suggestions are a per-exam admin setting, off by default, needing a written authorisation reference; removal of Gate 4 did not enable them anywhere. Suggestions never change marks; accepting one records the teacher's own step decision.
- Teachers upload Student Answer Sheets directly through the same pipeline as scanners; official documents are admin-only. Teachers resolve their own flags and OR rulings (the lead-examiner tier is gone).
- Teacher and scanner access is limited to assigned exams. Admin publishes or returns finalised results; CSV/XLSX export uses the standard library (no new installs).
- Known gap from the requested matrix: teachers cannot complete rescans, so a centre without a scanner cannot replace a bad page except by re-uploading the whole sheet.

## D28 — Machine draft scoring with teacher snippet review; simple local passwords (2026-12-19)
- User choices (asked with measured facts): teacher approves every sheet (Recommended) and a strict, adjustable cut-off (Recommended, default 90%).
- karma_web/autoscore.py drafts each step: answer area from the question number read on the page → PP-OCRv5 lines in it → M12 maths check against the step's auto-check value. Runs after processing only when the exam has an active scheme and AI suggestions are enabled (written authorisation).
- Only "award" can be confident. Every machine "no award", OR question, answer not found, question found twice, step without an auto-check value, or step with a non-confident prerequisite goes to the teacher. Teachers see doubtful steps as snippets, accept confident ones with one click as their own decisions, then finalise. Marks are only ever ws_step operations by the teacher.
- The confidence is the OCR model's own and is not calibrated against teacher marks; measured earlier on the topper sheet, question-number location found 1 of 7 answers, so expect most real items to need the teacher until handwriting improves.
- Scanner bulk upload leaves the booklet ID empty; the server assigns BK-<8 hex> (unique).
- Passwords admin/admin, teacher/teacher, scanner/scanner set by scripts/set_simple_passwords.py at the user's request. Acceptable only because the server listens on 127.0.0.1; change them before any network use.

## D29 — Completeness is checked per sheet (2026-12-19)
- User request: no "page N not captured" errors when a student's file is shorter than the exam's page count. Each sheet now expects the pages in its own uploaded file (`booklets.page_count`, migration 4395aaeaa186, backfilled from the uploaded documents); the exam's page count is only a fallback for old rows.
- Still caught: duplicates, withdrawn or superseded pages without a replacement, blank pages needing confirmation. No longer caught: pages the scanner never put in the file.

## D30 — Question numbers read from the question-number column (2026-12-19)
- User report: page 24 was suggested as Q24 (its printed page number) while it continues Ans30 from page 23.
- `find_markers(lines, page_no)`: when the printed "Space for writing Question Number" label is read, a number counts only inside that column and below the label (page numbers sit above it); "Ans30", "Ans. 30", "A30", "Q30", "Question No. 30", "30." and "30)" are accepted, including OCR's "An830." for "Ans30.". Without the label: left 30%, and a bare number equal to the page number in the top 10% is ignored.
- `answer_areas()`: an answer runs to the next question number read (also numbers outside the scheme); a page starting without a number continues the previous question (shown as "continues Qn"); bare numbers are ignored on sheets that label 3+ answers. Used by region suggestions and machine scoring.
- Live sheet BK-A897138C after the change (stored readings, no re-OCR): Q30 starts on page 23 and continues on pages 24–25; 29 pages had their markers corrected. Remaining misreads (e.g. a second "Q4" on page 4) stay suggestions for the teacher to accept or dismiss.

## D31 — Permanent deletion of closed exams; new exams assigned by default (2026-12-19)
- User report: the teacher dashboard showed only "Closed exams (2)" because the newest exam had no assignments. `POST /api/exams` now takes `assign_all` (default true): every active teacher and scanner is assigned and the audit records who. The admin's exam view carries `assigned` counts, and the dashboard warns when no teacher is assigned.
- `POST /api/exams/{id}/delete` (admin, `configure`): only for a closed exam; the admin retypes the set ID. A SQLite backup `karma.db.bak-before-delete-<id>-<time>` is written first (`keep_backup`, default true). `karma_web/purge.py` removes every row of the exam and the stored files no other exam uses; files are unlinked only after the commit.
- The audit log is kept (metadata only; deleting entries would break the hash chain) and gains an `exam_deleted` entry with counts and the backup path. Deleting is irreversible in the app; recovery is by restoring the backup.

## D32 — Automatic scheme versions; marks pre-filled from the key or split equally (2026-12-19)
- User request: "give random scheme versions or equally distribute the marks of that question amongst each step".
- An empty version on `POST /api/exams/{id}/schemes` becomes `v<n>-<4 hex>`.
- `draft_from_text` starts at "SECTION A" (the general instructions are skipped). Question marks come from section headers ("... of 2 marks each"), and "OR" plus the same number makes option B (choice rule `refer`). Step marks are the mark lines printed in the key (`1`, `½`, `½ + ½`) when the last ones add up to the question's marks; otherwise the marks are split equally, one step per mark. Each question records `marks_from` ("answer key" or "split equally").
- Questions carry an optional `marks`. On save, steps at 0 share what is left equally; `split_equally: true` (the "Split marks equally" button) re-splits every question. `incomplete()` reports options whose steps do not add up to the question's marks.
- These are draft defaults only. The admin checks them and activates; nothing is activated automatically. Measured on the live 30/6/2 key: 38 questions totalling 80 marks, no validation problems.

## D33 — Question marks from the question paper; keys without question numbers (2026-12-20)
- User report: a draft from the 430/4/3 key had two questions and no marks. That key prints no question numbers or section headers in its text layer (they are images), and its ½ marks are graphics.
- `paper_marks()` reads each question's marks from the question paper's instructions ("Section B, Questions no. 21 to 25", "SECTION B ... of 2 marks each").
- `_blocks_draft()` reads unnumbered keys as one question per dashed-line block, with marks at the far right of a line. Blocks are matched to the paper's questions in order only while their marks agree. After the first disagreement, the rest are split equally (one step per mark), because the order can no longer be trusted.
- Live 430/4/3: 38 questions totalling 80 marks; Q1–Q20 from the key, Q21–Q38 split equally; OR options for Q21+ are not detected (the admin adds them).

## D34 — MCQ auto-check by option letter; final-answer check values (2026-12-20)
- User choice: "MCQs + final answers (Recommended)".
- Drafts fill `check_method="choice"` and `check_result=<letter>` from "Answer (C) ..." lines, and set a final `= number` as the last step's check value where the key's text shows one.
- `autoscore._choice` awards only when every option letter read in the answer area is the key's letter and the confidence is at or above the cut-off. A different letter, several letters or none go to the teacher.
- Measured on the live 430/4/3 sheet (dry run, nothing written): 0/20 MCQs would be auto-checked. 11 answers were not located, 5 question numbers were read more than once, and the letters read had confidence 0.50–0.66. Only 3 lines on the 45 pages look like "number + letter". The limit is the general handwriting OCR (PP-OCRv5, not trained on these sheets), not the scheme. Fine-tuning needs written data rights and labelled pages, and waits for the user's go-ahead.
- Parser fix: answers start at "Answer (", "Answer:", "Solution", "Sol." or "Ans."; "answer is correct…" in the instructions no longer counts.

## D35 — Draft made on key upload; unread step marks split equally over the key's own steps (2026-12-20)
- User request: "automatically assign the marks ... less involving from the teacher and admin ... retrieve those marks and add an auto split for each step ... split it equally".
- Uploading an answer key with a text layer creates draft `v1-<hex>` if the exam has no scheme (`_auto_draft`, audited `automatic=True`). It is never activated automatically: the admin still checks and activates (CLAUDE.md, single-admin activation).
- Keys without question numbers are read by answers (`_answers_draft`): each "Answer (..)"/"Solution" starts a question; "OR" then "(b)" starts option B; stray "OR" lines between answers are ignored. Used only when the answer count equals the paper's question count; otherwise the D33 block reader applies.
- Steps are the key's own: a mark at the far right ends a step; a line ending in a long blank (where a ½ graphic was) ends a step with its mark unknown. `_fit_steps`: printed marks are kept and unread steps share what is left equally; if the printed marks already add up, unmarked lines join the previous step; if they cannot be used, all steps get equal shares; never less than one tick per step (extra steps merged).
- Measured on the 430/4/3 key (exam 6, from its pre-delete backup, read-only): 38 questions, 80 marks, every question keeps the key's text, `incomplete()` empty. Before: Q21–Q38 were empty "see answer key" stubs.

## D36 — English-style keys: numbered questions, (i)/(ii) parts, rubric marks; "any k of n" groups (2026-12-20)
- User request: "generate the marking scheme from the answer key that the admin will upload" (English key gave 18 instruction paragraphs as questions).
- `english_draft`: skips the instructions (starts at "Section A" after "MARKING SCHEME"); question marks from "a x b = c" (printed both ways round, so marks per part = total / parts counted) or a trailing number; steps from "(½ mark)" lines, rubric lines ("Format: 1 Mark", "Content - 2 Marks"), "(½ mark for …)", else one step per part; `_fit_steps` re-splits equally when marks do not fit. Used when it finds more questions with marks than the maths readers.
- "any one from (i) and (ii)" → OR options (refer). All parts required → one question, steps per part (keeps automatic answer-area mapping, which knows only "Qn"). "any k of n" → one question per part, `Q1(i)`…, with draft metadata `group`/`pick` (not in the core, so signed fingerprints are unchanged); answer areas for these are mapped by the teacher.
- Max total counts only k parts per group (`max_ticks`). Sign-off is refused (409) when a group has more than k parts marked: the extra-attempt rule is the user's decision (CBSE instruction 9 says keep the best-scoring answer; CLAUDE.md forbids silent maximising). Pending user choice.
- Live ENGLISH key (exam 2): 25 entries, max 40 = section totals 10+10+20, `incomplete()` empty.

## D37 — Scheme drafts only from the uploaded key (2026-12-20)
- User request: "remove all the choices of self draft and draft a marking scheme on your own … this is getting complicated".
- The exam page no longer offers "New version", "Draft from scheme PDF", "Blank draft" or "Import JSON". Every answer key upload with a text layer creates a new draft version `v<n>-<hex>` and opens it; the admin checks, edits and activates. The `POST /api/exams/{id}/schemes` endpoint stays (tests and scripts), without a UI button.

## D38 — The uploaded key's scheme is activated automatically when every check passes (2026-12-20)
- User request: "ACTIVATE IT AUTOMATICALLY". This overrides the CLAUDE.md line "admin … activates the scheme alone after validation" at the user's explicit instruction; the safeguard "require verified set and scheme versions" is kept by running the same checks as manual activation.
- After an answer key upload (admin only), the draft is activated by that admin (audit `scheme_activated`, `automatic=True`) when `_activation_problems` is empty: every step has marks and a description, core rules hold, and the total matches the exam's maximum marks if set.
- It stays a draft, with the reason returned in `auto_activation` and shown on screen, when a check fails or when any answer sheet of the exam has started marking (sheets keep the version they started with; switching mid-marking would mix schemes).
- Scheme max marks count only k parts of an "any k of n" group (`doc_max_ticks`).
- Addendum (2026-12-20): the paper's printed "Maximum Marks : N" corrects the exam's maximum when the scheme total equals N (audit `exam_max_marks_from_paper`); opening an exam as admin makes the scheme if a key exists without one, and retries activation of an untouched automatic draft (`doc.auto`, removed on any admin edit). Live ENG (exam 2): max 80 → 40 from the paper; v2-9641 activated automatically (25 questions, 40 marks).

## D39 — Extra attempts in "answer any k of n": the teacher rules which part does not count (2026-12-20)
- User choice: "TEACHER WILL GRADE but I want a self generated marking scheme" (scheme stays automatic, D35–D38; the teacher decides extra attempts).
- Workspace `set_not_counted` (replayed as `ws_not_counted`, audited `question_not_counted` / `question_counted_again`): needs a reason; the part scores 0 as `excluded_by_choice` with note "not counted: <reason>"; undo with "Count again". Never chosen automatically, never by comparing scores.
- `POST /api/booklets/{bid}/questions/{qid}/not-counted` (permission `mark`, only for grouped parts). Sign-off still refuses (409) while a group has more than k parts counted, now telling the teacher to mark the extra part(s) "Not counted". The evaluation screen shows the warning and the buttons.

## D40 — Vision marking with Claude, behind the per-exam AI authorisation; benchmark before use (2026-12-20)
- User choice: option A ("hosted vision AI + benchmark"), aiming for the model to mark ≥90% of steps and ask the teacher only when unsure.
- `karma_web/vision_marker.py`: one streamed request per sheet to `claude-opus-5-5` (effort high, structured JSON output, server-side refusal fallback `fallbacks: "default"`): all page images (resized to the size Claude processes, so pixel boxes map back), the scheme and the key text. Per step: award / no_award / unsure, confidence, evidence, page and box. Written as MachineScore rows (`vision: …` reasons), so Quick review and "Accept all as my decisions" are unchanged.
- Runs only when the exam's AI setting is on (admin, written authorisation; the screen now says images go to the Claude API) AND the server has `KARMA_VISION_MARKER=claude`. Any failure → audit `vision_marking_failed` and the local scorer.
- Skips the teacher only for a located answer with an award/no-award decision at or above the exam's cut-off (prerequisites confident for awards). Unsure, not attempted, OR with both options, missing position → teacher. A confident no-award (unlike the local scorer) is offered for bulk acceptance, because the 90% target needs it; the teacher still accepts it.
- `scripts/benchmark_marking.py --exam ID`: read-only; re-marks teacher-marked sheets in memory (suggestions the teacher accepted are excluded) and reports coverage and accuracy at cut-offs 0.80–0.98, by MCQ/written, and sheet-total differences; report under D:/KARMA_DATA/app/benchmarks.
- Not yet measured: no credentials on this machine and no teacher-marked sheets. Nothing has been sent to the API.

## D41 — Maths answers: PP-OCRv5 boxes + TexTeller 3 as a second stage; pilot-only (2026-12-21)
- Bake-off (option B, 40 pages / 417 lines, MathWriting, evaluation only): PP-OCRv5 boxes + TexTeller CER 0.112, exact 0.739, flip 0.070, 0 corrections of student mistakes, confidence AUROC 0.80. Rejected: PaddleOCR-VL-1.6 (CER 0.129); Qwen3-VL-4B (CER 0.086 but corrected 6.5% of student mistakes and needed 15 GB); PP-OCRv5 alone (CER 0.454). Results `$KARMA_DATA/bakeoff/results.md`; code `karma_ml/ocr_bakeoff/`.
- PP-OCRv5 stays the page reader for every subject (orientation, question-number markers, page quality, boxes). Maths-routed exams get a resumable background CPU stage that reads answer lines with TexTeller (`karma_web/processing.py` `_maths_pass`, `karma_web/reading.py`). No speed target: the user said "we are just testing and building the grading and OCR"; speed work (T036) dropped.
- TexTeller is pilot-only, as TrOCR was (D20): its training data includes public handwritten-maths test sets, so the human-split numbers may be inflated.
- Routing is explicit per exam (`exams.reader`); "" means automatic from the subject (`\bmath` → maths, else text). Admin-only change, audited. Science stays on the text reader.
- LaTeX is converted to linear text by a whitelist walk (`karma/scoring/latex.py`); mixed numbers such as `2\frac{1}{2}` are refused. Teachers see linear text with a LaTeX toggle.
- Calibration (T037): TexTeller is overconfident; no gate pair reached 0.97 line precision. Defaults are the strictest grid point, `KARMA_MATHS_MIN_CONF` 0.99 and `KARMA_MATHS_MIN_TOKEN` 0.90 (precision 0.85, Wilson lower bound 0.81, coverage 0.70). Maths machine suggestions stay teacher-reviewed.
- Supersedes part of D40: `approve-confident` accepts only confident award suggestions; no_award always goes to the teacher (also fixes a vision-marker no-award bug).
- Not validated on Indian handwriting or real booklets; T038 gates any real exam.
