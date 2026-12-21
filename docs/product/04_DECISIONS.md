# KARMA: decisions (this conversation)

Decisions are numbered **K1…** to avoid clashing with the repo's own D1–D41 (in `CBSE/docs/DECISIONS.md`). Where one changes a repo decision, the repo decision is named.

| ID | Date | Decision | Rationale | Changes repo decision |
|---|---|---|---|---|
| K1 | 2026-12-21 | KARMA is a **proof-of-concept**. The eventual customer is the **CBSE board** | User direction | — |
| K2 | 2026-12-21 | Goal: **replace manual answer-book checking with automated marking at lower cost**. Core function: question + marking scheme + answer → marks | User direction; research shows OSM alone does not cut labour cost | Reframes the pilot from "examiner-controlled" to "automated with teacher fallback" |
| K3 | 2026-12-21 | **AI marks whatever it can; teachers mark the rest** | User direction | **Overrides D28** (machine drafts are suggestions only) and the "AI never changes marks" safeguard |
| K4 | 2026-12-21 | What the AI may mark is decided by a **calibrated confidence threshold** | User choice over a question-type rule | — |
| K5 | 2026-12-21 | Accuracy bar: on auto-marked items, AI mark within **±10% of max marks (rounded up to 0.5)** on **≥95%** of items, against teacher marks | User choice; ±1 was too loose for 1-mark questions | Replaces the 0.97 precision target used in T037 calibration |
| K6 | 2026-12-21 | **Local/open models only**, CPU on the dev laptop (16 threads, 31 GB, no CUDA) | User choice: cost and data control | **Drops D40** (Claude vision marking) from scope |
| K7 | 2026-12-21 | PoC subjects: **Class 10 Maths, a theory subject, English/languages**. Input is **handwritten scans** for all | User choice | Extends beyond the maths-first pilot |
| K8 | 2026-12-21 | Data: the team writes questions, schemes and handwritten answers, and also uses the 6 CBSE maths sets in KARMA_DATA. The **team creates ground-truth marks** (none known) | User | — |
| K9 | 2026-12-21 | Deliver **two separate demos**: **A** (maths booklet, one CBSE set) and **C** (per-question marking API) | User choice | — |
| K10 | 2026-12-21 | Timeline: **small prototype within a few days** | User | — |
| K11 | 2026-12-21 | PoC success = **cost per booklet + teacher time saved + accuracy vs teachers + working demo** | User | — |
| K12 | 2026-12-21 | Dead, unused and incorrect code is **only flagged in docs** for now, and not re-flagged. No code cleanup yet | User | — |
| K13 | 2026-12-21 | Documentation lives in **`the local KARMA workspace\KARMA_DOCS`**. The repo's `docs/` is not updated | User | Repo docs are superseded where they conflict |

| K14 | 2026-12-21 | **Haiku subagents are not used.** Opus handles thinking, planning, design, review and security. Sonnet handles everything else, including menial reading and writing, docs and commits | User: Haiku "wastes tokens"; Sonnet with narrow briefs is cheaper overall | — |
| K15 | 2026-12-21 | **Keep the current tech stack** (Python/FastAPI/SQLAlchemy/SQLite + React/Vite/TS/Tailwind; ONNX Runtime, llama.cpp). Phase 2 evaluates targeted swaps only: TexTeller on ONNX Runtime instead of torch; llama.cpp as a separate server; a durable SQLite job queue; `uv` + lockfile; optional AMD iGPU acceleration as an experiment | The bottleneck is model compute (about 600 s/booklet), not the web stack. Python is required for SymPy, ONNX and the OCR ecosystem. A rewrite would cost weeks against a few-day target | — |

| K16 | 2026-12-21 | Continue in a **fresh public GitHub repo owned by drskittless**, starting from the Phase 1 tree as one initial commit. The old repo (`rajatgupta8845/KARMA---Solutions-Team-project`) and the local `CBSE` folder stay as the archive. Use a fresh GitHub Project board | User. Public makes branch protection free; a fresh history keeps old artefacts out | — |
| K17 | 2026-12-21 | **Docs and shared memory live in the repo:** `docs/product`, `docs/team`, `docs/memory` (one file per decision, a devlog per person, single-writer STATUS) | User; all 3 devs and both AI tools see the same context | Supersedes K13 once the repo is set up |
| K18 | 2026-12-21 | **AGENTS.md in every folder is canonical. CLAUDE.md beside it is exactly `@AGENTS.md`.** The root AGENTS.md tells agents to read the folder chain before editing. Enforced by a CI check | Claude loads subfolder CLAUDE.md on demand, while Codex loads AGENTS.md only root→cwd. One source of truth for both | — |
| K19 | 2026-12-21 | **Phase 2 is split into two lanes with disjoint paths plus an integrator.** Lane A, engine & evaluation: Rajat, Claude Code. Lane B, workflow, API & UI: Parth, Codex. Integrator: drskittless (setup, contracts, ground truth, merges). The lanes meet only at the frozen `karma/contracts/`, and Lane B uses a fake service until A lands | User, plus the Kartavya OS ownership/contract pattern | Supersedes the single-session Phase 2 prompt |
| K20 | 2026-12-21 | **CI only, no paid AI PR review.** A protected `main` requires a PR, 1 CODEOWNERS approval and green `backend` / `frontend` / `context` checks. Squash merge only | User | — |
| K21 | 2026-12-21 | Data is shared as **`KARMA_DATA_SHARE.zip`** (models, CBSE sets, demo), sent privately by the integrator, never in git. Ground truth is shared the same way | User; the repo is public | — |
| K22 | 2026-12-21 | **8 agent roles**, defined once in `.claude/agents/*.md`, with `.codex/agents/*.toml` pointing to them: integrator, architect, security-reviewer (Opus / high reasoning); builder-engine, builder-workflow, qa-tester, scribe, git-clerk (Sonnet / default) | The Kartavya OS skeleton sized down for 3 people; K14 | — |

## Repo decisions that remain in force
These were not discussed and are still in force:
- D27: three roles.
- Hash-chained audit.
- Rescans supersede earlier pages and invalidate dependent marks.
- Totals are recomputed from step marks.
- Teacher sign-off, then admin publish.
- Ambiguity is never scored as zero.
- OR questions are never silently maximised.

They are compatible with K3: an AI mark is just another recorded, audited, overridable step mark.
