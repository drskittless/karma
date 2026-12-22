# KARMA Phase 2 status

**Writer:** integrator only. Update after setup checks and merges.

## Now (2026-12-22)
- **Phase:** team setup complete. Phase 2 lanes may start.
- **Repo:** public at https://github.com/drskittless/karma.
- **`main` is protected by two rulesets:**
  - **Checks and history (no bypass):** required checks `backend`, `frontend` and `context` (branch must be up to date), linear history, no force-push, no deletion.
  - **Review:** PR required, 1 approval, CODEOWNERS review, squash merge only. The repo admin (integrator) may bypass review only, so integrator PRs still need green CI.
- **People:** rajatgupta8845 (Lane A) and parthmehrotra-py (Lane B) have Write access. Issues #2–#21 are labelled and assigned.
- **Project board:** [KARMA Phase 2](https://github.com/users/drskittless/projects/1).
- **Lane A:** A-1 to A-5 are in open PRs #23 to #30, under review. Nothing is merged yet.
- **Lane B:** not started. Next is B-1 (#13).
- **Integrator:**
  - I-1 (#2): the contract is frozen in this setup PR; close #2 when it merges.
  - GT-1 (#3): writing packs and the marking page are ready. No paper is marked yet.
  - GT-2 (#4): Class 10 Science and Maths (K25). Not started.
  - Send `KARMA_DATA_SHARE.zip` privately to both developers.
- **Blockers:** none.

## Promised by the integrator
Agreed on [#4](https://github.com/drskittless/karma/issues/4#issuecomment-7954913626). Formats are in `docs/team/PHASE2_SPLIT.md` section 3.

| Promise | For | State |
|---|---|---|
| At least 5 typed transcripts of handwritten GT-2 answers, from calibration writers | A-4 (#9) | not started; needs the GT-2 answers |
| GT-2 `team/questions.json`, answer images and `marks.csv` | A-4 (#9), A-5 (#10) | not started |
| Name the main marker for GT-2 | A-5 (#10) | not decided |
| File formats for `regions.json`, main markers and GT-2 | A-5 (#10) | done |

## Last verified checks (Windows, `scripts/check.sh` via Git Bash, 2026-12-22)

| Check | Result |
|---|---|
| Backend pytest | 298 passed, 0 failed, 0 skipped |
| Research tests | 27 passed, 0 failed, 2 skipped (need `KARMA_RUN_MODELS=1`) |
| Alembic | single head; scratch upgrade/downgrade/upgrade passed |
| Frontend | typecheck passed; Vitest 27 passed; build passed |
| Model manifests | passed with `KARMA_DATA_DIR` set (skipped in CI, which has no private data) |
| Context, CODEOWNERS, forbidden files, decision index | passed |

The backend count is Phase 1's 281, plus 17 contract and adapter tests. CI runs the same checks on every PR. A Windows job runs weekly and on manual dispatch.

## Phase 1 reference baseline
These are historical Phase 1 results, reported in `docs/product/02_STATUS_AND_STATS.md`, not verification of this repo:
- pytest 281 passed / 0 skipped;
- research 27 passed / 2 skipped;
- frontend 27 passed, with typecheck and build successful.
