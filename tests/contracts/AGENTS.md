# tests/contracts: frozen service contract tests

Owner lane: Integrator
Agent: integrator; qa-tester for assigned contract test work.

## Owns
- `conftest.py`, `test_marking_contract.py`

## Public API
- The shared pytest contract suite for fake and real marking services.

## Depends on
- `karma.contracts` public API only; synthetic in-memory schemes.

## Invariants
- No private models, files, student data, databases or network calls.
- Fake and real service behavior must satisfy the same structural safety rules.
- Set `KARMA_CONTRACT_SERVICE_FACTORY=module.path:FactoryName` to add a zero-argument real service to the same conformance tests.

## Do / Don't
- Cover exact fractions, OR routing, missing/ambiguous input and step-award bounds.

## Test
- `uv run --frozen python -m pytest -q tests/contracts`

## Last verified
- 2026-12-21; initial contract freeze.
