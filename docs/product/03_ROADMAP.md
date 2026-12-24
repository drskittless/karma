# Rubrica: what needs doing

*Last updated 2026-12-21. Target: **a small prototype within a few days**, as two separate demos (A and C), on the CPU-only dev laptop with local models.*

## Phase 1: few-day prototype

### Day 0: ground truth and data (team, about half a day)

**Ground truth is the critical path.** Without it, nothing can be measured.

1. **Mark one CBSE set by hand.** Recommended: *2024 Standard 30-2-1* (32 pages), or *2023 Basic 430-6-3* (25 pages, smallest).
   - Record one row per question: `set, question, max_marks, teacher_mark, marker, notes`.
   - Have a second team member re-mark about 30% of questions, to show human-to-human agreement.
2. **Write a small theory and English set.**
   - About 10 questions with marking schemes. Write each scheme as numbered points with marks.
   - About 5 handwritten answers per question, from different writers, deliberately spanning full, partial and wrong answers.
   - Scan them, and mark them as in step 1.
3. Keep these files outside the repo in `KARMA_DATA/groundtruth/`, e.g. CSV plus scans.

### Day 1: Demo C maths path and measurement harness
- Build a per-question entry point (`mark_question`) that reuses `TexTellerLines`, `try_linear` and `verify_step`. It returns marks, confidence, per-step evidence and a route.
- Build a harness that, given ground truth:
  - applies the tolerance rule (±10% of max, rounded up to 0.5);
  - reports **accuracy on auto-marked items**, **coverage**, **per-question timings** and **compute seconds**;
  - picks the threshold where accuracy is ≥95%.

### Day 2: Demo C theory/English path
- Read handwritten lines with PP-OCRv5. Its accuracy on handwriting is unmeasured, so record CER against a hand transcription of a few answers.
- Score with a **local LLM via `tools/llama.cpp` on CPU**.
  - Default: the **Qwen3-VL-4B GGUF already in `KARMA_DATA/models`**, used text-only, so nothing needs downloading.
  - It scores each scheme point, quotes evidence, and gives an award clamped to the scheme's marks.
  - Student text is treated as untrusted. If it can't read the answer, it refers to a teacher.
- Calibrate the threshold on the team set. Report coverage at ≥95% within tolerance.
- *Option, if text-only scoring is weak:* have the VLM read the image directly. This was 87 s/page in the bake-off, so use it for crops only.

### Day 3: Demo A maths booklet
- Add an **auto-mark mode**. Machine scores above the calibrated threshold are recorded as **machine-set marks**, tagged with model, evidence and threshold. Everything else lands in the teacher queue.
  - This replaces the suggest-only rule for the demo exam (decision K4).
  - Teachers can still override any AI mark, and sign-off is still required.
- Fix only the audit issues that would break or falsify the demo:
  - the release/export flag bug (A2 HIGH 1);
  - the maths stage dying on one bad crop and retrying forever (A4);
  - `"3 5"` parsed as 15 (A2), which would create false awards.
- Add a booklet summary: AI-marked share, items referred, totals, compute time.

### Day 4: run, measure, write up
- Run Demo A on the ground-truth set. Run Demo C on the maths questions plus the theory/English set.
- Record the four success metrics in `KARMA_DOCS/05_RESULTS.md`:
  - accuracy within tolerance on auto-marked items, and coverage;
  - teacher minutes: time the team marking referred items vs the whole booklet;
  - compute seconds per booklet, converted to ₹ per booklet using the overview cost formula;
  - demo recordings or screenshots.
- Report failures and skips separately from passes. Never claim an unmeasured number.

## Phase 2: after the prototype (pilot readiness)

| Item | Why |
|---|---|
| Mark all 6 CBSE sets plus more team-written scripts, double-marked (300–500 pages) | Defensible accuracy and calibration not tuned in-sample |
| Speed: drop the 3-pass orientation, batch inference, cache models, possibly a smaller maths model | About 600 s per booklet now; CBSE scale needs far less |
| MCQ / one-word / numeric fast path | Cheapest coverage gain; MCQ auto-check is 0/20 today |
| Fix the remaining audit HIGH/MEDIUM items (correctness, security, replay scaling) | Required before any real data |
| Remove or isolate the code flagged in the audit | Smaller, clearer codebase. The user deferred this |
| Durable job queue; PostgreSQL; MFA; centre isolation; encryption at rest | Repo tasks T022 and T023; needed for real CBSE data |
| Sample-audit workflow ("AI-marked, teacher-signed") | Regulator acceptability (see Ofqual note in the overview) |

## Open questions (not yet answered)

1. Who on the team does the ground-truth marking, and are any of them experienced CBSE evaluators? This affects how credible the accuracy claim is.
2. Which CBSE set is the Demo A set? The plan suggests 2024 Standard 30-2-1.
3. Which theory subject: Science or Social Science? Which English section: reading, writing or literature?
4. Is the plaintext `KARMA_DATA/app/demo_users.txt` to be deleted? This was flagged in the security audit.
5. Is a model download acceptable if Qwen3-VL-4B text-only scoring is too weak (e.g., a 7–8B instruct GGUF)?
