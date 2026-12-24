# frontend/src/components: Reusable accessible UI components.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `Documents.tsx`, `EvaluationPanel.tsx`, `Layout.tsx`, `MachineSuggestions.tsx`, `Marksheet.tsx`, `PageImage.tsx`, `PageViewer.tsx`, `SchemeEditor.tsx`, `Snippet.tsx`, `ui.tsx`

## Public API
- Default/named component exports imported by `pages/` (for example `Layout`, `PageViewer`, `Marksheet`, `SchemeEditor`).

## Depends on
- `../lib/` helpers only.

## Invariants
- Label inputs, support keyboard use, avoid nested interactive controls.
- Show original page evidence beside machine text; never present suggestions as official marks.
- `useFileUrl` gives a URL only for the sha asked for, never the previous image; `PageViewer` ignores drags until the image is shown.
- `PageViewer` `overlays` are read-only labelled boxes; `forgetFiles` drops cached images whose files were deleted.

## Test
- `cd frontend; npm test`

## Last verified
- 2026-12-22; owner checked against ownership list.
