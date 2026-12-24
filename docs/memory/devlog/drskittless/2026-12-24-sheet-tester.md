# 2026-12-24 · Answer Sheet Tester, stage 1

## Done
- Trial page behind `KARMA_SHEET_TESTER=on` (off by default): upload, page viewer, turning pages, answer and evidence boxes, Cancel, Clear all.
- Checked in the browser with a made-up sheet and stand-in boxes, not the trained models.

## Next
- Connect the loader from issue #63 through `Models` in `karma_web/sheet_tester.py`. Until then the page says the models are missing.
- Stage 2: readings, question numbers, corrections and turning pages upright automatically.

## Gotchas
- The loader must do the masking, the 12 px padding and the checksums. The tester only supplies upright pages at 150 DPI.
- Trial only (K27): suggestions, never marks.
