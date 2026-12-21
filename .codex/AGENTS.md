# .codex: Codex project settings

Owner lane: Integrator
Agent: integrator

## Owns
- `config.toml`, `agents/`

## Public API
- Project MCP server wiring and custom agent declarations.

## Depends on
- OpenAI Codex project config schema; canonical agent text in `.claude/agents/`.

## Invariants
- Token is read from `GITHUB_PERSONAL_ACCESS_TOKEN`; no credential literals.
- Codex agent files point to canonical Claude agent definitions and require the AGENTS.md chain.

## Do / Don't
- Use only verified supported fields. Project config is loaded only for a trusted project.

## Test
- Parse TOML, inspect config without printing secrets, run context check.

## Last verified
- 2026-12-21; official Codex docs reviewed.
