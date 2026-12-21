# .github: GitHub automation and collaboration templates

Owner lane: Integrator
Agent: integrator; git-clerk for authorized GitHub operations.

## Owns
- `CODEOWNERS`, `pull_request_template.md`, `workflows/`, `ISSUE_TEMPLATE/`

## Public API
- CI job names `backend`, `frontend`, and `context` are required check names.

## Depends on
- `docs/team/COLLABORATION.md`, `docs/team/OWNERSHIP.md`, project issue list and scripts/check.

## Invariants
- `contents: read`; no paid AI review; no secrets in pull-request CI.
- Required check names must match ruleset settings after publication.

## Do / Don't
- Keep templates aligned with team rules. Do not change remote settings without a separate user `yes`.

## Test
- Inspect workflow triggers and run local `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial setup.
