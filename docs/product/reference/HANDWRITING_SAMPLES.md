# Handwriting samples for the recogniser benchmark (D20)

To measure how well a model reads handwriting, we need real handwritten pages with exact typed transcriptions.
Use only pages written by you or by people who agree to it. **No real student scripts** (no data rights yet).

## What to write (20–30 pages is enough for a first comparison)
- A4 ruled paper, blue or black pen, normal exam speed. Mix several writers if you can.
- About half maths working (CBSE Class X style: arithmetic progressions, equations, fractions, ×, ÷, =, brackets,
  square roots), half short theory answers (Science, 3–5 sentences).
- Include some realistic mess: a crossed-out word, a correction above the line, uneven lines.

## Scan
- 200–300 dpi, colour. Phone-scanner apps are fine. Save as `page01.png`, `page02.png`, … (or one-page PDFs).

## Transcribe
- For each page make `page01.txt` with **exactly** what is written, one text line per written line.
- Keep the writer's mistakes (if they wrote "evaparate", type "evaparate"). Leave crossed-out words out.
- Use `x` for ×, `/` for ÷ or fraction bars written inline, `sqrt(...)` for √.

## Put them here and tell Claude
`D:\KARMA_DATA\hwr_samples\` (outside OneDrive). Then the benchmark is:

```
D:/KARMA_ENV/Scripts/python -m karma_ml.hwr.benchmark D:/KARMA_DATA/hwr_samples --models ppocr trocr
```

It reports CER (character error rate: 0.10 ≈ 1 wrong character in 10), WER (word error rate) and seconds per page,
per model and per page. The numbers are valid for that sample set only.

## Smoke test already run (font-rendered, NOT handwriting)
`scripts/make_hwr_smoke.py` → 3 pages typed in Windows script fonts (D:\KARMA_DATA\hwr_smoke). This only proves the
pipeline runs:

| Model | CER | WER | s/page | Typical errors |
|---|---|---|---|---|
| PP-OCRv5 server (ONNX) | 0.025 | 0.13 | 1.4 | 60→40, 8→S, 0→O, t→+ |
| TrOCR base handwritten | 0.125 | 0.53 | 15.6 | "=" and "+" read as "-"; prose perfect |
