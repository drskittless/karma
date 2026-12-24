# Rubrica Phase 2 status

**Writer:** integrator only. Update after setup checks and merges.

## Now (2026-12-22)
- **Phase:** team setup complete. Phase 2 lanes may start.
- **Repo:** public at https://github.com/drskittless/rubrica.
- **`main` is protected by two rulesets:**
  - **Checks and history (no bypass):** required checks `backend`, `frontend` and `context` (branch must be up to date), linear history, no force-push, no deletion.
  - **Review:** PR required, 1 approval, CODEOWNERS review, squash merge only. The repo admin (integrator) may bypass review only, so integrator PRs still need green CI.
- **People:** rajatgupta8845 (Lane A) and parthmehrotra-py (Lane B) have Write access. Issues #2–#21 are labelled and assigned.
- **Project board:** "KARMA Phase 2", project 1 on the drskittless GitHub account.
- **Lane A:** A-1 to A-4 and A-5 part a are merged (#23 to #27, #29, #30). A-5 part b is open (#28) and follows the data package format (K26).
- **Lane B:** B-1 onwards are in open PRs.
- **Integrator:**
  - I-1 (#2): the contract is frozen in this setup PR; close #2 when it merges.
  - GT-1 (#3) and GT-2 (#4): Maths and Science data packages (K26). No package is ready yet.
  - Single-question demo (#11, #17): in open PRs.
  - Send `KARMA_DATA_SHARE.zip` privately to both developers.
- **Blockers:** none.

## Promised by the integrator
Formats are in `docs/team/PHASE2_SPLIT.md` section 3. They replace the ones agreed earlier on [#4](https://github.com/drskittless/rubrica/issues/4).

| Promise | For | State |
|---|---|---|
| Data package format | A-5 (#10) | done |
| A Maths data package | A-5 (#10) | not ready |
| A Science data package, with at least 5 typed transcripts | A-4 (#9), A-5 (#10) | not ready |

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
