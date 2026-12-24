# Rubrica: project overview

*Last updated 2026-12-21. Product source-of-truth document in this repository; team collaboration rules live under `docs/team/`.*

## 1. What Rubrica is

Rubrica is a **proof-of-concept prototype for automated marking of CBSE board-exam answer books**.

**Core capability.** It takes a question, the official marking scheme and a student's handwritten answer, and returns **the marks that answer earns**, with a confidence level and a reason. Wrapped around that is a booklet workflow: scan, reconcile pages, mark, finalise, publish.

**Operating principle.** The AI marks whatever it can mark reliably, and teachers mark the rest. Reliability is decided by a measured **confidence threshold**, not by question type.

## 2. Customer and why it matters

- **End customer (if productised):** the **CBSE board**.
- **Problem:** CBSE evaluates about 2.2–2.4 crore answer books a year for Classes 10 and 12, about 46 lakh students in total. Today that is either fully manual or teacher-on-screen. Either way it is labour-intensive, slow and error-prone. In 2018, 6.9% of verification requests changed marks.
- **Where the market is in 2026:**
  - CBSE moved **Class 12 to On-Screen Marking (OSM)**. The vendor quoted ₹25.74 per booklet, and 98.66 lakh books were scanned. Teachers still mark every answer on screen.
  - **Class 10 is still marked on paper.**
  - The OSM rollout brought complaints: about 68k sheets rescanned, 13.5k marked manually, a pass-rate drop, and a procurement review.
- **Rubrica's pitch:** take marking labour itself out of the loop, which OSM does not do. Run on cheap local compute, and send only uncertain answers to teachers.

Full sourced research: [research/02_CBSE_EVALUATION_MARKET.md](research/02_CBSE_EVALUATION_MARKET.md).

## 3. Cost logic (the business case)

| Route | Cost per answer book | Basis |
|---|---|---|
| Manual (paper) | **~₹116** (upper bound) | CBSE 2024-25 actuals: examiner + paper-setter pay ₹263.76 cr + TA/DA + transport, divided by about 2.38 cr books |
| OSM (scan + teachers on screen) | **~₹126** | ₹25.74 vendor price plus human marking, which does not go away |
| **Rubrica** | **₹25.74 + compute + (1 − coverage) × ₹111** | Compute on local CPU, estimated at ₹2–10 per booklet. *Coverage* = share of marks the AI sets on its own |

*ESTIMATE, not measured.* Rubrica beats manual cost once the AI auto-marks more than about **23%** of marks, and beats OSM above about **14%**. At 50% coverage it is about ₹86 per book. At 70% it is about ₹64.

So the **number that sells Rubrica is coverage at the required accuracy**. Section 4 sets that accuracy bar.

## 4. Success criteria for the PoC (all four required)

1. **Accuracy against teachers.** On items the AI auto-marks, its mark is within **±10% of the question's max marks, rounded up to the nearest 0.5**, on **≥95%** of items. This means ±0.5 for 1–5 mark questions. Measured against independent teacher marking.
2. **Teacher time saved.** Measured minutes per booklet: manual versus Rubrica, where teachers mark only the referred items.
3. **Cost per booklet.** Measured compute time on the target hardware, plus teacher time, converted using the formula in section 3.
4. **Working demo.** Two separate demos (see [01_WORKFLOW.md](01_WORKFLOW.md)):
   - **Demo A:** a full maths booklet for one CBSE set.
   - **Demo C:** a per-question marking API.

## 5. Scope of the PoC

| In scope | Out of scope (for now) |
|---|---|
| Class 10 **Maths** (6 real CBSE sets 2023–25 in `KARMA_DATA`) | Class 12 maths notation (calculus, matrices) |
| **Theory subjects**, e.g. Science/Social Science short answers | Cloud LLMs, including the Claude vision marker |
| **English/languages**, short and long answers | Multi-centre deployment, PostgreSQL, MFA |
| **Handwritten scans** as input for all subjects | Live CBSE integration and real candidate data |
| Local/open models, **CPU only on the dev laptop** (16 threads, 31 GB RAM, no CUDA) | GPU-dependent models |

**Data.** The team writes its own questions, marking schemes and handwritten answers. It also uses the 6 public CBSE maths sets, which include 212 handwritten pages. **None of these sheets has known marks**, so the team must mark them to create ground truth.

**Timeline.** A **small prototype within a few days.** See [03_ROADMAP.md](03_ROADMAP.md).

## 6. Key positioning risk (recorded, not blocking)

The UK regulator Ofqual said in Jan 2026 that AI as the *sole* determinant of a mark does not comply with its rules. It saw more promise in quality assurance. CBSE may take a similar view.

Rubrica's design keeps a teacher in the loop for every uncertain item, and the whole booklet still gets teacher sign-off. The demo should present auto-marked items as **"AI-marked, teacher-signed"**, with sample audits. This is a pitch and compliance question for later, not a PoC blocker.

## 7. Document map

| Doc | Contents |
|---|---|
| [README.md](README.md) | Index |
| **00_PROJECT_OVERVIEW.md** | This file: aim, customer, cost case, success criteria, scope |
| [01_WORKFLOW.md](01_WORKFLOW.md) | Roles, current implemented workflow, target workflow, Demo A and Demo C |
| [02_STATUS_AND_STATS.md](02_STATUS_AND_STATS.md) | What's built, module status, stats, tests, data, models |
| [03_ROADMAP.md](03_ROADMAP.md) | What needs doing: the few-day prototype plan, then the pilot |
| [04_DECISIONS.md](04_DECISIONS.md) | Decisions made in this conversation and how they change the repo's design |
| [CONVERSATION_LOG.md](CONVERSATION_LOG.md) | Everything discussed, in order |
| research/ | Codebase map (01), CBSE market and cost research (02) |
| audit/ | Deep-audit findings: important, unused and incorrect code (A1–A6 plus the 00 summary) |
