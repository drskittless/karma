# K18: AGENTS.md in every folder is canonical. CLAUDE.md beside it is exactly @AGENTS.md. The root AGENTS.md tells agents to read the folder chain before editing. Enforced by a CI check

- Date: 2026-12-21
- Decision: AGENTS.md in every folder is canonical. CLAUDE.md beside it is exactly @AGENTS.md. The root AGENTS.md tells agents to read the folder chain before editing. Enforced by a CI check
- Rationale: Claude loads subfolder CLAUDE.md on demand, while Codex loads AGENTS.md only root→cwd. One source of truth for both
- Changes repo decision: —
