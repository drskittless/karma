# docs/product/audit: Phase 1 audit reports.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `00_AUDIT_SUMMARY.md`, `A1_DEAD_AND_UNUSED_CODE.md`, `A2_CORE_LOGIC_CORRECTNESS.md`, `A3_SECURITY_AND_PERMISSIONS.md`, `A4_ML_PIPELINE.md`, `A5_FRONTEND.md`, `A6_TESTS_DOCS_HYGIENE.md`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Audit findings describe deferred work. Do not turn a finding into a code change without an owned issue.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
