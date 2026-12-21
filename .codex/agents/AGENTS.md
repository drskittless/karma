# .codex/agents: Codex custom roles

Owner lane: Integrator
Agent: integrator

## Owns
- `integrator.toml`, `architect.toml`, `security-reviewer.toml`, `builder-engine.toml`, `builder-workflow.toml`, `qa-tester.toml`, `scribe.toml`, `git-clerk.toml`.

## Public API
- `name`, `description`, and `developer_instructions` are the required Codex custom agent fields.

## Depends on
- Canonical role definitions in `.claude/agents/<role>.md` and the relevant AGENTS.md chain.

## Invariants
- Instructions explicitly require reading the canonical Claude role and the folder context chain.

## Do / Don't
- Do not override parent sandbox, approval or MCP settings from a custom agent file.

## Test
- Parse all files as TOML and run the context check.

## Last verified
- 2026-12-21; official Codex custom-agent schema reviewed.
