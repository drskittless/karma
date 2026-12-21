# .github/workflows: CI workflows

Owner lane: Integrator
Agent: integrator

## Owns
- `ci.yml`

## Public API
- Required jobs are named `backend`, `frontend`, `context`.

## Depends on
- `scripts/check.ps1`, `scripts/check.sh`, and lockfiles.

## Invariants
- Run on pull requests, push to main and merge queue; cancel superseded runs; contents read only.
- No model downloads or credentials in the pull-request path.

## Do / Don't
- Keep weekly Windows smoke separate from required Linux checks.

## Test
- Validate YAML and compare commands against the local check scripts.

## Last verified
- 2026-12-21; initial setup.
