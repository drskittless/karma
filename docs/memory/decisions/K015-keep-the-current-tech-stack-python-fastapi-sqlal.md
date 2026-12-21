# K15: Keep the current tech stack (Python/FastAPI/SQLAlchemy/SQLite + React/Vite/TS/Tailwind; ONNX Runtime, llama.cpp). Phase 2 evaluates targeted swaps only: TexTeller on ONNX Runtime instead of torch; llama.cpp as a separate server; a durable SQLite job queue; uv + lockfile; optional AMD iGPU acceleration as an experiment

- Date: 2026-12-21
- Decision: Keep the current tech stack (Python/FastAPI/SQLAlchemy/SQLite + React/Vite/TS/Tailwind; ONNX Runtime, llama.cpp). Phase 2 evaluates targeted swaps only: TexTeller on ONNX Runtime instead of torch; llama.cpp as a separate server; a durable SQLite job queue; uv + lockfile; optional AMD iGPU acceleration as an experiment
- Rationale: The bottleneck is model compute (about 600 s/booklet), not the web stack. Python is required for SymPy, ONNX and the OCR ecosystem. A rewrite would cost weeks against a few-day target
- Changes repo decision: —
