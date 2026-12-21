# frontend/src/components: Reusable accessible UI components.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `Documents.tsx`, `EvaluationPanel.tsx`, `Layout.tsx`, `MachineSuggestions.tsx`, `Marksheet.tsx`, `PageImage.tsx`, `PageViewer.tsx`, `SchemeEditor.tsx`, `Snippet.tsx`, `ui.tsx`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Label inputs, support keyboard use, avoid nested interactive controls, and show original evidence beside machine text.

- Show original page evidence beside machine text; never present suggestions as official marks.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
