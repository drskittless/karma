# Rubrica: workflow

*Last updated 2026-12-21.*

## 1. Roles (as built)

Exactly three roles exist. They are enforced on the server (`karma/access.py`, `karma_web/api.py`) and mirrored in the UI (`frontend/src/lib/auth.tsx`). The audit confirmed the server and UI matrices are identical, and found no cross-exam access.

| Role | Can | Cannot |
|---|---|---|
| **Admin** | Create exams; upload question paper and scheme; build/activate scheme; manage users and assignments; publish/return results; export; read audit; settings | Mark or sign off |
| **Teacher** (assigned exams only) | Capture/check pages; request rescans; mark step-wise; correct recognised text and mapping; refer/adjudicate; review machine marks; finalise (sign off) | Publish |
| **Scanner** (assigned exams only) | Capture; confirm blanks; release; rescan | See the answer key, scheme, marks or results |

## 2. Current implemented workflow (repo @ `5d2113c`)

```
Admin: create exam → upload question paper + scheme PDF → draft scheme from PDF → edit → activate (validated)
   → assign teachers & scanners
Scanner: upload booklet PDF → pages checksummed → background job: render, PP-OCRv5 lines, orientation,
   question-number markers, (maths exams) TexTeller maths lines
   → reconcile (missing/duplicate/stray/blank) → rescans supersede old pages → release
Teacher: start marking → per-step marks with evidence (exact fractions)
   ← machine DRAFT scores (autoscore: SymPy check vs scheme "auto-check value")
     teacher accepts/rejects each; "approve confident" bulk action
   → refer / adjudicate OR choices → sign off (blocked if anything unresolved)
Admin: publish (only if sign-off is current, else 409) or return to teacher → XLSX export → close/reopen/purge exam
```

Design properties worth keeping:
- **State is a command log replayed through the core rules.** There is one rules engine.
- **The audit is hash-chained.**
- **Totals are recomputed on the server.**
- **Ambiguity is never scored as zero.**

Today's machine output is **suggest-only**. It never writes a mark (decision D28 in the repo).

## 3. Target workflow (decided 2026-12-21)

The change: **the AI sets marks on its own wherever its calibrated confidence clears the bar. Teachers mark only what is referred.**

```
Inputs per question:  question text  +  marking scheme (steps, marks, rules)  +  handwritten answer region
        │
        ▼
1. Locate answer        page → question-number markers → answer region (teacher can relink)
2. Read                 maths:    PP-OCRv5 lines → TexTeller LaTeX → linear text
                        theory/English: PP-OCRv5 handwriting lines (local) → text
3. Mark against scheme  maths:    per-step SymPy checks vs scheme values (verify_step)
                        theory/English: local small LLM (CPU, quantised, llama.cpp) scores each
                                    scheme point with quoted evidence from the answer
4. Confidence           combine reading confidence + marking confidence → calibrated score
5. Route                score ≥ threshold  → AI MARK (recorded as machine-set, with reason + evidence)
                        score <  threshold → TEACHER QUEUE (teacher marks from scratch or edits)
6. Total & sign-off     totals recomputed from step marks; teacher signs off booklet; admin publishes
7. Measure              every AI mark keeps its evidence; a sample is double-marked to keep the
                        ≥95% within-tolerance claim honest
```

**Threshold rule.** The threshold is set per subject and question type from calibration data. Pick the lowest confidence at which AI marks fall within **±10% of max marks, rounded up to 0.5**, on **≥95%** of items. The rest goes to teachers.

**Coverage** is the share of marks the AI sets. It is the headline business metric, because it drives teacher time and cost (see 00_PROJECT_OVERVIEW §3).

## 4. Demo A: maths booklet, one CBSE set

| Step | Who/what | Uses existing code? |
|---|---|---|
| Admin creates exam for one set, e.g. 2024 Standard 30-2-1, uploads question paper and marking scheme | UI | Yes |
| Scheme drafted from the PDF, corrected by admin, activated | schemes_io.py | Yes, though the PDF draft needs manual correction |
| Scanner uploads the handwritten answer sheet | processing.py | Yes |
| Answers located and read (PP-OCRv5 + TexTeller) | processing.py, reading.py | Yes (about 600 s per 32-page booklet today) |
| AI marks each step; items above threshold are **set as marks**, the rest go to the teacher queue | autoscore.py | **Change needed:** today it writes drafts only |
| Teacher marks the referred items, signs off; admin publishes | MarkingPage, ReviewPage | Yes |
| Report: AI-marked share, accuracy vs team ground truth, teacher minutes, compute seconds | — | **New** |

## 5. Demo C: per-question marking API

A standalone endpoint or CLI with no booklet UI.

```
POST /api/mark-question   (or: python -m karma_mark ...)
in:  question text, scheme (steps + marks + accepted answers/points), max marks, subject,
     answer = image (crop/page) or text
out: { marks, max_marks, confidence, route: "auto" | "teacher",
       steps: [{step, awarded, evidence_text, box}], reason, timings }
```

- **Maths:** reuse `TexTellerLines` + `try_linear` + `verify_step`.
- **Theory/English:** PP-OCRv5 handwriting reading, plus a local quantised LLM prompted with the scheme points. It must quote evidence and return a per-point award. Scores are clamped to the scheme's marks.
- **Guards:** student text is treated as untrusted data, so instructions in an answer are never followed. The model is never shown the answer key as something to copy from. If it cannot read the answer, it returns `route: teacher`, never 0.
