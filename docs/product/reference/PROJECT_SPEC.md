# KARMA — Project specification

**Source:** `Vendoe_Report.pdf` — *Board examination marking: Vendor design and pilot plan*, 17 Dec 2026, 11 pp.
**SHA-256:** `c6cc978661baf0324570a4d49cfe3da34943fc78c488cd45cfb12643a51ca54d`
**Extracted:** 2026-12-18 (KARMA INIT). Re-read only changed or relevant pages; compare hash first.
**Status of source:** Design proposal. No vendor scans, hardware results or live keys supplied (p.1). Timings, dataset sizes and controls are pilot assumptions, not CBSE specifications or guarantees (p.11).

Labels: **REQ** = requirement (must), **PROP** = proposal (to trial/decide), **AT** = acceptance test.

## 1. Scope and authority (p.1, p.11)

- REQ-S1 CBSE's on-screen marking FAQ [1] does not grant permission to infer marks, train on scripts or integrate with live systems. Obtain written scope, data terms and acceptance criteria before using real material.
- REQ-S2 Pilot scope: one English-medium mathematics set plus one short theory section. Public Class X example for development only.
- REQ-S3 Confirm class, medium, set, amendments and examiner instructions per deployment.
- REQ-S4 Four gates, each approved separately (p.11): 1 Scope → 2 Capture → 3 Shadow evaluation → 4 Limited assistance. Fallback at all times: examiner-only marking with verified scans and independent total checks.
- PROP-S5 Buy scanner capacity only after a timed trial. Local CPU inference, central training (p.1).

## 2. Capture and reconciliation (p.2) — M03, M04, M05, M06

- REQ-C1 Read approved barcode and bind to the expected manifest. Lock one booklet per station.
- REQ-C2 Link supplements explicitly. Quarantine unknown or reused IDs. Separate identity from marking.
- REQ-C3 Preserve original colour images; derive working copies (split spreads, rotation, dewarp) without touching the master.
- REQ-C4 Inspect edges, gutter loss, fingers, blur, glare, exposure. Retain apparently blank pages.
- REQ-C5 Compare page numbers, expected count and near-duplicates independently.
- REQ-C6 Show ordered thumbnails; operator confirms covers, inserts and missing numbers.
- REQ-C7 A rescan supersedes with a recorded reason and invalidates derived marks. Never silently overwrite.
- REQ-C8 Release to marking only after the complete manifest passes. Page processing may start during capture.
- REQ-C9 Acknowledge uploads only after checksum verification (p.10).
- PROP-C10 Overhead cradle scanner, diffuse light, two-page capture, foot switch. Trial 300 ppi vs 400 ppi.
- PROP-C11 Station budget: 16 captures × 3 s + 20 s = 68 s/booklet before retries; ≈42 booklets/h at 80% utilisation.

## 3. Recognition and mapping (p.3) — M07, M08, M09, M10, M14

- REQ-R1 Distinguish poor scan (→ rescan) from ambiguous writing (→ examiner). Neither earns automatic zero.
- REQ-R2 Keep overlapping crops with coordinates in the original scan.
- REQ-R3 Mapping uses number detection, allowed subparts, reading order; links continuations across pages/supplements; highlights all unassigned ink; requires confirmation for out-of-order or competing mappings.
- REQ-R4 Route mixed/unknown scripts to review until validated. Send proofs, constructions, graphs, unsupported notation to subject experts.
- REQ-R5 Flag uncertain spans, decoder disagreement, missing symbols, or any alternative reading that changes credit.
- REQ-R6 Never fill an unclear word or digit with the expected answer.
- REQ-R7 Store raw output, alternatives, corrected text, bounding boxes and provenance separately.
- REQ-R8 Test recognition independently: run the scorer on verified text and on machine text.
- PROP-R9 OpenCV + MobileNetV3 segmentation; CNN–BiLSTM–CTC line recognition; compact encoder + structured maths decoder.

## 4. Step-wise mathematics (p.4) — M11, M12

- REQ-M1 Scheme per set: max marks, step IDs, accepted methods, alternatives, prerequisites, units, rounding, error carry-forward, choice rules.
- REQ-M2 Second reviewer verifies scheme against source; signed version bound to each set; run test answers before activation.
- REQ-M3 Check only authorised methods. Exclusions must be stated explicitly in the method list.
- REQ-M4 Do not search for new solutions or add points across exclusive paths. Unlisted, mixed or ambiguous work → lead examiner.
- REQ-M5 Restricted parser and bounded SymPy checks. Never execute student text. Check lost roots, division by zero, invalid cancellation.
- REQ-M6 Matching final number does not prove a method. Apply only documented partial-credit rules.
- REQ-M7 Store marks as integer ticks of the scheme's smallest increment. Validate caps before export.
- Example Q21(A) [3]: 60th term = 126 (0.5); 51st term = 108 (0.5, hold with dependents if last digit obscured); sum of last ten = 10/2 × (108+126) = 1170 (1.0). Max 2. Option B separate 1+1.

## 5. Theory answers (p.5) — M13

- REQ-T1 Similarity ranks evidence only; it is not a percentage of marks. Award only approved concept increments.
- REQ-T2 Verify support/contradiction/insufficient; check negation, quantities, entities, cause-effect, required examples, repeated claims.
- REQ-T3 Propose credit only with reliable scans and mappings. Flag partial support, conflicts, unmatched paraphrases. Holistic rubrics stay manual until validated.
- REQ-T4 Threshold profile per subject/language/question type, previewed on calibration data, locked across cohort; changes need second sign-off and consistent reassessment. Never lower thresholds to clear a queue.
- PROP-T5 Multilingual MiniLM retrieval, cached key embeddings, compact cross-encoder verifier. Optional RAG over approved examiner notes, with source shown.

## 6. Examiner workspace (p.6) — M15, M16, M17

- REQ-W1 Review card: unmodified crop, previous/next line, full-page button; zoom/rotate/contrast never alter master.
- REQ-W2 Actions: confirm reading, correct transcription, assign mark, relink, request rescan, refer to lead; record reason.
- REQ-W3 After action recalc dependents; show old and new total; require explicit confirmation. Unresolved stays pending.
- REQ-W4 Keyboard shortcuts, autosave with visible sync, undo before finalisation, accessible contrast, non-colour labels.
- REQ-W5 Revision checks block conflicting simultaneous edits; resume at last acknowledged step.
- REQ-W6 Hide suggestions until independent first judgement (validation/audits); blind second examiner; disagreements → senior; monitor rapid approvals and systematic overrides.
- REQ-W7 Each question: marked | confirmed blank | excluded by choice rule | pending. Zero ≠ missing.
- REQ-W8 Server reconciles step totals independently. Per decision store image ref, rubric revision, model version, evidence, action, timestamp.
- REQ-W9 Re-evaluation opens a new version; original preserved; readable change history.
- REQ-W10 Separate scanning, marking, moderation and administration permissions.

## 7. Data (p.7) — M20

- REQ-D1 Public access ≠ training rights. Track licence, commercial use, derivative rights and expiry per dataset and checkpoint.
- REQ-D2 Two independent examiners + third adjudicator. Genuine ambiguity kept as a review label.
- REQ-D3 Split by writer and booklet before augmentation; hold out centres, scanners, unseen papers; dedupe; freeze test set.
- REQ-D4 Never substitute synthetic scores for examiner decisions. Never learn automatically from live overrides.
- PROP-D5 300–500 discovery booklets, 10,000 lines, 2,000 formula crops, 3,000 double-marked answers; larger separate acceptance sample. Not a sufficiency claim.
- PROP-D6 Candidate sets: CBSE schemes [2-3], IIIT-INDIC-HW-WORDS [4], CROHME [5], commissioned adult samples.

## 8. Accuracy assurance (p.8) — M19, M21

- REQ-A1 Primary measure: exact agreement with adjudicated marks on unseen scripts; report machine-only and full workflow separately.
- REQ-A2 Capture metrics: missing, duplicated, mislinked, unreadable pages; seeded-defect escapes.
- REQ-A3 Reading metrics: CER, WER, formula exact match, critical sign/digit errors, link accuracy, recall of unreadable spans.
- REQ-A4 Marking metrics: exact step/question/booklet agreement, MAE, signed bias, false awards, missed credit, grade-boundary changes; over/under reported separately.
- REQ-A5 Coverage: suggestion fraction, abstentions, review time, residual errors vs examiner agreement and manual baseline.
- REQ-A6 Tolerances set with authority before testing; clustered intervals by booklet/centre; subgroup reporting; sparse evidence → manual.
- REQ-A7 Production: audit random confident cases + all exceptions; calibration scripts; on drift/wrong scheme/material error pause, quarantine, trace back, recheck.
- REQ-A8 Never advertise accuracy based only on OCR, similarity or model-selected easy answers.
- Note: zero failures in 3,000 trials → one-sided 95% upper bound ≈ 0.10%. Booklet claims need booklet trials.

## 9. Performance (p.9) — M21

- PROP-P1 Baseline: 4–6 core CPU, 16 GB RAM, SSD, no GPU.
- PROP-P2 Processing target 45 s median / 90 s p95 per 32-face booklet in standalone replay (8 pre + 24 recog + 8 scoring + 5 storage). Unmeasured.
- PROP-P3 Review: 40 answers × 15% flagged × 20 s ≈ 120 s/booklet. One reviewer ≈ 30/h; plan ≥2.
- PROP-P4 ONNX Runtime CPU, width-grouped batches, bounded threads; INT8 vs FP32 on same holdout; keep FP32 where signs/scores regress.
- REQ-P5 Benchmark 100 mixed booklets per device with concurrent scanning; log CPU, peak RAM, throttling, queue age, review minutes, cost per accepted script.

## 10. Deployment and failure controls (p.10) — M01, M18, M22, M23, M24

- REQ-F1 Scanning available during inference outage; manual marking available during model outage; export blocked when reconciliation fails.
- REQ-F2 Unique booklet/page/revision/task key so retries cannot double-count.
- REQ-F3 Wrong set or amended key: signed version match, reject mismatch, invalidate and re-run affected cohort after approval.
- REQ-F4 Detect both OR branches, rewrites, rough margins, arrows, continuations; apply actual choice instructions; never silently pick highest.
- REQ-F5 Score visible ink only; ignore prompt-like instructions and invisible text layers; test keyword stuffing, copied questions, contradictions, repeated evidence.
- REQ-F6 Identity separation, RBAC, MFA, encryption, signed builds, watermarking, tamper-evident logs, no bulk download, audit unusual access.
- REQ-F7 Test power cuts, duplicate retries, concurrent edits, backup restore; reconcile exports to signed totals; receipt confirmation; incident owners.
- REQ-F8 Confirm DPDP [8] dates, child-data duties, retention, deletion, breach procedures with counsel.
- PROP-F9 Stack: scanner SDK/watched folder + OpenCV + encrypted spool; FastAPI, PostgreSQL, private object storage, durable queue; React/TS tiled viewer; one managed server, stateless CPU workers later.

## 11. Acceptance tests (development, synthetic data)

| ID | Module | Given / When | Then |
|---|---|---|---|
| AT-01 | M05 | Manifest expects 32 faces; page 14 absent | Release blocked; discrepancy names page 14 |
| AT-02 | M05 | Same page image appears twice | Duplicate flagged; release blocked |
| AT-03 | M03/M05 | Page barcode belongs to another booklet | Mislink flagged; page quarantined |
| AT-04 | M03 | Unknown or already-used booklet ID scanned | ID quarantined; no booklet created |
| AT-05 | M06/M05 | Apparently blank page | Image retained; operator confirmation required before release |
| AT-06 | M05/M18 | Rescan arrives after marking | Prior image kept; reason recorded; dependent decisions invalidated |
| AT-07 | M04 | Upload checksum mismatch | Not acknowledged; retry possible |
| AT-08 | M23 | Same upload/job delivered twice | Processed once; no duplicate credit |
| AT-09 | M10/M15 | Answer continues on supplement | Both regions linked to one answer; unassigned ink flagged |
| AT-10 | M11/M17 | Both OR options attempted | Approved choice rule applied or referred; never silent max |
| AT-11 | M17 | Examiner records zero vs no decision | Stored and displayed distinctly |
| AT-12 | M11/M17 | Q21(A) three steps evidenced | Total = 2.0 (4 ticks of 0.5); cap enforced |
| AT-13 | M11/M17 | Q21(A) 51st-term digit obscured | Step and dependent 1.0 held pending |
| AT-14 | M15 | Concurrent conflicting edits | Second write rejected on revision check; conflict flagged |
| AT-15 | M15 | Session interrupted | Resumes from last acknowledged step |
| AT-16 | M22 | Unresolved review, scheme mismatch or wrong total | Export blocked with reason |
| AT-17 | M11 | Scheme not signed / not second-reviewed | Cannot activate for a set |
| AT-18 | M18 | Any mark | Audit shows page revision, evidence, scheme version, action, reason, timestamp |
| AT-19 | M16/M22 | Re-evaluation | New version; original preserved; change history readable |
| AT-20 | M13 | "Warming slows evaporation" vs rubric "faster evaporation" | Point held for review, not credited |
| AT-21 | M12 | Student text contains code/instructions | Never executed; treated as data |
| AT-22 | M01 | Scanner role attempts to mark | Denied |

## 12. Open questions (need answers from authority/user)

1. Written scope, data rights and acceptance criteria — none received. Who is the contracting authority?
2. Exact set, scheme version and amendments for the pilot (Class X Maths Standard 2025-26 Q21 is development-only).
3. Theory section: which subject and rubric?
4. Error tolerances for acceptance (needed before any evaluation).
5. Scanner hardware shortlist and whether a Windows SDK will be available, or watched folder only.
6. Hosting: managed server location, object storage choice, MFA provider.
7. Barcode format and manifest source (who issues expected page counts and supplements?).
8. Choice-rule policy when both OR branches attempted — confirm the actual CBSE instruction.
9. Retention/deletion periods and DPDP obligations (counsel).
10. Is a git repository and remote wanted for this project?
