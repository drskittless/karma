# A4 - ML pipeline audit (read-only)

Scope read: karma_ml/**, karma_web/{processing,reading,autoscore,vision_marker}.py, karma/scoring/{maths,latex,theory,shadow}.py, scripts/{benchmark_marking,make_hwr_smoke}.py, requirements-ml.txt, config.py (settings), plus KARMA_DATA/bakeoff/{results.md,calibration.md,truth.jsonl,pages_manifest.json} and models/MANIFEST*.tsv. No CLAUDE.md opened, nothing executed, no model run. Tags: CONFIRMED = read in code/data; SUSPECTED = inferred, needs a test. Paths are relative to the local KARMA workspace\CBSE unless prefixed KARMA_DATA.

## 0. Bottom line

The only ML that can plausibly reduce marking cost today is: PP-OCRv5 (detect + page lines + question-number markers) -> TexTeller line reader -> `latex.py` whitelist -> SymPy `maths.verify_step` -> teacher confirms. It works on the bake-off set at line CER 0.11, but (a) the bake-off is not CBSE handwriting, (b) the confidence gate is only 85% precise (target 97%), (c) it is ~14x slower than the 45 s/booklet target on the machine used, and (d) it only covers answers that have a machine-checkable `check_result`. Compute cost is negligible (about USD 0.02-0.04 per booklet); the cost question is accuracy and teacher review time, not CPU. Nothing supports a claim of "automated marking" yet; what exists is "machine-drafted step suggestions for teacher confirmation", which is also what the code claims.

## 1. What contributes vs dead weight

| Piece | Verdict | Evidence |
|---|---|---|
| PP-OCRv5 det+rec ONNX (`karma_ml/hwr/recognizers.py:120-221`, 170 MB) | KEEP - load-bearing: page lines, question-number markers (`processing.py:89`), MCQ letters, orientation, the line boxes TexTeller reads | CONFIRMED |
| TexTeller 3 line reader (`recognizers.py:438-513`, 1.19 GB fp32 safetensors) | KEEP, but isolate (see 2.6, 5). Bake-off winner: CER 0.112, exact 0.739, digit F1 0.932 | CONFIRMED results.md |
| `karma/scoring/latex.py` + `maths.py` (465 lines) | KEEP - this is the real product logic: deterministic, bounded, refers rather than guesses | CONFIRMED |
| `autoscore.py` | KEEP, but it has two paths (maths reader vs PP-OCR text). The PP-OCR-text maths path (`autoscore.py:105-115`) is nearly useless: PP-OCR exact match on maths is 0.08 (results.md), so it mostly yields "no_award -> teacher". Useful only for MCQ letters | CONFIRMED |
| Page quality (`processing.py:181-212`) | KEEP, cheap, no model | CONFIRMED |
| `vision_marker.py` (Claude vision marker) | ISOLATE. Off by default (`vision_marker.py:80`), but sends full page images to an external API (docstring lines 10-12); incompatible with CBSE-grade data handling and the repo's own safeguards (real scripts have no data rights, HANDWRITING_SAMPLES.md:4). No results exist (no benchmark output found). Useful only as an offline upper-bound comparison on synthetic/consented data | CONFIRMED |
| `scripts/benchmark_marking.py` | KEEP but retarget: it is the only script that measures teacher agreement (the metric that matters) yet is wired only to the Claude marker, not to the local `autoscore` path | CONFIRMED |
| Layout training (`karma_ml/layout/train_doclaynet.py` 246 lines, `export_onnx.py` 84) | CUT/archive. `LAYOUT_NOTE` (`processing.py:42`) says the detector is never run; 0.175 mAP on DocLayNet; no importer outside itself; no layout model in KARMA_DATA/models. Drags torch, torchvision, pycocotools, pyarrow, onnx into requirements-ml.txt | CONFIRMED |
| TrOCR (`recognizers.py:224-252`, `RECOGNISERS["trocr"]`, `hwr/benchmark.py` default `--models ppocr trocr`) | CUT. Non-commercial IAM fine-tune, superseded by the bake-off, weights not in models/ | CONFIRMED |
| Theory pipeline (`karma/scoring/theory.py` 138, `karma_ml/theory/onnx_models.py`, `eval_nli.py`) | PARK. Not imported by karma_web at all (only by eval_nli and tests); MiniLM/DeBERTa weights are absent from KARMA_DATA/models (only TexTeller, hwr, PaddleOCR-VL, qwen3-vl-4b present). Out of scope for the maths pilot. Keep the pure-python file in an `experimental/` area; drop the ONNX loaders until a theory pilot exists | CONFIRMED |
| Shadow scoring (`karma/scoring/shadow.py`, `karma_web/shadow_store.py`) | VESTIGIAL. Autoscore writes `MachineScore` rows directly, not `Proposal`/`ShadowLog`; `ShadowLog` is never instantiated outside tests; only the `Hidden` exception class is imported (`api.py:28`). `shadow_store.propose_maths` (`api.py:989,1170`) is a second, parallel suggestion store. Docstrings still refer to "gate 4" (db.py:245), which D27 removed. Consolidate into `MachineScore` | CONFIRMED (usage), SUSPECTED (that the shadow_store path is redundant; audit A-api should confirm) |
| Bake-off VLM candidates (PaddleOCR-VL-1.6 1.8 GB, Qwen3-VL-4B 3.2 GB, llama.cpp zip in MANIFEST_bakeoff.tsv) | CUT the candidates and delete weights after archiving results.md (VL: 42-87 s/page, 4-15 GB RSS; both lose to ppocr+TexTeller on speed, and Qwen has a 6.5% "correction" rate = turns a wrong student equation right). KEEP `make_pages.py`, `score.py`, `run.py` as the regression harness (tests/test_ocr_bakeoff.py exists) | CONFIRMED |
| `scripts/make_hwr_smoke.py` | CUT. Windows-font "handwriting", hardcoded `C:/Windows/Fonts` and `D:/KARMA_DATA` (lines 476, 488); superseded by make_pages | CONFIRMED |
| requirements-ml.txt | FIX. Header says "Optional" but the default maths reader (`config.py:33` `KARMA_MATHS_MODEL=texteller`) hard-requires torch, torchvision, transformers at runtime. Conversely pyarrow/pycocotools/onnx are layout-only. Split into `requirements-reader.txt` (torch, torchvision, transformers) and drop the rest | CONFIRMED |

## 2. Quality / fragility findings

2.1 Orientation heuristic - `processing.py:38,281-289,334-339`
- Runs the full PP-OCR detect+recognise three times per page (0/90/270) = ~3x the PP-OCR cost (~3 s/page, ~96 s per 32-page booklet) just to pick an angle. CONFIRMED.
- `ANGLES = (0, 90, 270)`: 180 degrees (upside-down scan) is never tried, though `_rotate` supports it. CONFIRMED.
- Score is the unweighted mean line confidence. A wrong angle yielding a few garbage boxes with high confidence can beat the right angle with many mixed-confidence lines; the only guard is "<3 lines at every angle" (line 336). SUSPECTED; no orientation accuracy was ever measured (api.py:348 advertises it anyway).
- Blank/near-blank pages go through all three reads and end in the "booklet majority" fallback. There is no blank-page detector. CONFIRMED.
- Better: decide orientation once from a downscaled image (detector box aspect/ PP-OCR textline-orientation classifier) or at capture time; add 180.

2.2 Line merging - `recognizers.py:164-178`
- Greedy: tallest boxes seed lines; a box joins the line whose union y-extent it overlaps >=25% of its own height. Because the line's extent grows as boxes join, a tall fraction/integral/sum box can bridge two consecutive handwritten lines and fuse them into one line (then TexTeller reads two equations as one crop, and `try_linear` refuses it). Slanted baselines and axis-aligned boxes make this worse. SUSPECTED (structural; bake-off pages are neat rendered rows so it would not show there).
- Detector: `contours[:1000]` arbitrary cap (line 147); a full-size zero mask is allocated per contour (line 151), O(contours x pixels) - SUSPECTED perf hotspot; axis-aligned `boundingRect` loses rotated text.

2.3 Ported TexTeller pre/post-processing - `recognizers.py:255-430`
- Faithful port with attribution (Apache-2.0). Positives: manifest sha256 + refuse unlisted files + `trust_remote_code=False` (lines 450-461) - good supply-chain hygiene.
- `assert` statements inside `_tt_change` (lines 367-369, 376-377): stripped under `python -O`, and an AssertionError on odd model output is not caught per line. `read_lines` has no per-crop try/except, so one malformed crop aborts the page, and `_maths_pass` (`processing.py:509-515`) then stops the entire booklet's maths stage. SUSPECTED.
- Poison-page retry loop: after that failure the document is `processed` but `_missing_pages` (`processing.py:547-560`) still reports `maths_lines IS NULL`, so every later `enqueue` re-runs the same failing page; there is no attempt counter or dead-letter state. SUSPECTED.
- Trimming uses 4-corner mode background and fixed threshold 15 (line 285); ruled/shadowed/photographed paper (real CBSE sheets are ruled, scanned) will keep the ruling lines inside the crop. Never tested on scans. CONFIRMED untested.
- Duplicate `\textbf` rule (line 410) - harmless.
- Truncation: `MAX_NEW_TOKENS=256` from "longest bake-off line: 51 tokens" (line 445) - tuned to the test set; a long real line (words + maths) gets confidence 0 and goes to the teacher (safe failure, but silent coverage loss).

2.4 Confidence math - `recognizers.py:476-489`, `autoscore.py:120`, `reading.py:107`
- Confidence = mean max-softmax of a greedy decode, min token = lowest. Greedy max-prob is systematically overconfident: the bucket conf>=0.98 holds 340 lines of which 279 are correct (82%) (calibration.md); confidence AUROC is 0.797 overall and 0.759 on human lines (results.md). So "0.99" does not mean 99%. CONFIRMED.
- `reading.py:107` averages line confidences unweighted for a page/region figure (long and 1-token lines count equally). Minor.
- `autoscore.py:98` : a confident "award" is allowed whenever mean>=0.99 and min token>=0.90, shipped with measured precision 0.85 (config.py:35-37 admits "no pair reaches the 0.97 target"). The teacher reviews every sheet (design decision), so this is a review-ordering aid, not unattended marking - but "needs_teacher=False" rows invite automation bias if the UI pre-accepts them. SUSPECTED UI risk.

2.5 LaTeX -> linear and the checker - `latex.py`, `maths.py`
- Design is sound: whitelist walk, refuses ambiguity (digits across braces, `2\frac12`, `\cdot` between digits, thousands separators), caps on depth/length/exponents. Good.
- Coverage is the weakness, not correctness: no units, degrees, percent, trig/log (refused, `latex.py:31`), inequalities, sets, matrices, multi-answer ("x = 2, 3"), `\begin{aligned}` multi-line working, vectors, geometry/proof/graph/construction answers. Bake-off: only 280 of 408 lines (69%) convert, on generic MathWriting expressions, not CBSE working. CONFIRMED.
- `latex.py:94`: `_WORDS`/`_FUNCS` substring test refuses legitimate products of variables (`by`, `at`, `is`, `it`, `or`, `ab` containing a function name such as `lim`-like runs). Errs to referral. SUSPECTED minor.
- `maths.py:266` regex treats spaced `x` between operands as multiplication; `maths.py:410` `parse_chain` splits on `=` so `<=`/`!=` mis-parse or refuse. `verify_step` credits a value if ANY chain element equals the target (line 458) after validating transitions - reasonable; a wrong-but-consistent chain is NOT_EVIDENCED only through the transition check, so carry-forward errors need scheme support (prerequisites exist in autoscore).
- Symbol-heavy `sp.expand` is bounded by MAX_EXP=12 and 120 tokens but has no wall-clock timeout; worst case a CPU stall in the job thread. SUSPECTED low.
- MCQ `_LETTER` regex (`autoscore.py:174`) also matches sub-part labels like "(a)", "b)" inside working, so an MCQ area containing "(a)" can read as an option. Defaults to teacher unless it equals the key, so risk is a false award when the key is A/B/C/D and the student labels a sub-part. SUSPECTED.

2.6 Threads / locks / timeouts / memory
- `reading.py:13,30-41`: the global `_lock` is held for the entire model load (1.19 GB read + sha256 of the whole file via `verify_model_files`, ~tens of seconds) and every `_model()` caller blocks on it. A failed load is not negatively cached: each request retries the load under the lock. SUSPECTED.
- `reading.py:19,54-63`: `INFERENCE_TIMEOUT_S=30` is a lock-acquire timeout only; there is no inference timeout or cancellation. A hung generate holds the per-model lock forever; background jobs wait up to `JOB_WAIT_S=600` (`processing.py:41`) and then fail. CONFIRMED.
- `recognizers.py:456` `torch.set_num_threads(threads)` is process-global, stacked on ONNX intra-op threads (`_session`, line 113-117) and the web server's threadpool: oversubscription on a 4-6 core box. SUSPECTED.
- Two detector sessions can be alive (`PPOCRv5.det` and `TexTellerLines._det`, lines 191 and 511). Peak RSS measured 2.46 GB for ppocr+TexTeller (results.md), but it lives inside the web process, one copy per uvicorn worker; two workers = ~5 GB and a 1.19 GB fp32 model that could be bf16/int8 (not evaluated). One slow `Jobs` thread (`processing.py:564-607`) processes one document at a time, so a single process yields exactly one booklet at a time regardless of core count.
- Job design is otherwise good: per-page commits, resume on restart (`processing.py:572-575`), failure isolation. Recovery requeues only `processing`, not `failed`.
- `processing.py:42-43`: `LAYOUT_NOTE` string is appended to every document message - dead UI text.

2.7 Hardcoded paths / thresholds
- `D:/KARMA_DATA` fallback: `recognizers.py:31`, `theory/onnx_models.py:213`, `make_hwr_smoke.py:488`; `[redacted local machine path]` default in `ocr_bakeoff/run.py:20`; `D:/KARMA_ENV` in benchmark_marking docstring. `DATA/MODELS` are computed at import time (`recognizers.py:34-37`) so changing `KARMA_DATA` after import is ignored. CONFIRMED.
- Magic numbers with no measured basis: `MIN_LINES_TO_DECIDE=3`, `MIN_TEXT_LAYER_CHARS=20`, `edge_ink>0.08`, sharpness `0.35*median` (`processing.py:39-40,195,209`), detector `min(bw,bh)<3`, `min_overlap=0.25`. None validated on scans. CONFIRMED.
- Question-number marker regex `_QMARK` (`processing.py:85`) and the "Space for writing Question Number" label heuristic are the single point of failure for answer location. Every downstream score depends on PP-OCR reading handwritten "Q12"/"Ans 12" correctly; accuracy of that step has not been measured. CONFIRMED unmeasured.

## 3. Is the evaluation sound?

Not yet, for any claim beyond "the pipeline runs and is directionally good".
1. Data: 40 synthetic pages, 417 lines (313 "human", 104 "synthetic") from MathWriting test (Google, CC BY-NC-SA, evaluation only) composed onto A4 canvases (pages_manifest.json). Lines are isolated expressions from many writers (writer ids unpublished), rendered from ink - no paper, ruling, shading, pen bleed, scan skew, folds, multi-column margins, mixed prose+maths, crossings-out, diagrams, or CBSE booklet layout. Not Indian school students. The 104 synthetic lines are composed from single human symbols.
2. Contamination: DECISIONS.md D41 itself says TexTeller's training data includes public handwritten-maths test sets so human-split numbers "may be inflated". Treat 0.138 human CER as optimistic. SUSPECTED for MathWriting specifically; confirm TexTeller 3's training sources.
3. Calibration is in-sample: gates (0.99 / 0.90) were chosen and reported on the same 408 matched lines (calibration.md); no hold-out, no cross-validation, no confidence intervals on thresholds. Lines cluster within 40 pages and are not independent. 9 of 417 lines are "unmatched" and excluded, a survivorship effect on the gate.
4. Target: precision 0.97 was not reached at any coverage; best 0.852 (Wilson lower 0.806) at 70% coverage. In the false-equation set (62 lines) the gate still passes ~59 false equations (fe_pass=59) - expected, because the gate measures reading fidelity not student correctness; what matters is that 3-4 of them were passed while misread. To claim "precision >= 0.97 at 95% confidence" you need roughly >= 100 consecutive error-free confident lines (rule of three: error < 3%/n) and realistically >= 700-1,000 independent confident lines at an observed ~1% error. The current n=284 confident lines cannot support it even at 0 errors for a 99% claim.
5. Metric: CER/exact/SymPy-equivalence/"flip" are line-reading proxies. The business metric is step-level award agreement with an independent adjudicated mark on a real exam, and total-mark deviation per booklet. benchmark_marking.py implements this but only for the Claude path and has not been run. No inter-examiner baseline (human re-evaluation disagreement) is recorded, so "as accurate as manual" has no denominator.
6. Missing slices: subgroups (writer legibility, school, ink colour, left-handed), scan DPI/quality, page types (blank, rough work, supplementary sheets), failure recovery, orientation accuracy, marker (question-number) read accuracy, step-location accuracy, latency on target hardware.

Evidence needed before ANY claim of automated marking:
- 300-500 real, consented/data-rights-cleared CBSE-style maths pages (scanned at the capture DPI), double-marked by two teachers with adjudication, split into dev (tune gates) and a locked test set.
- Step-level confusion matrix (award/no-award/refer) vs adjudicated marks, with Wilson/bootstrap intervals, per question type; wrong-award and wrong-no-award rates separately (a wrong award leaks marks, a wrong no-award harms students).
- Booklet-level total deviation distribution and proportion of booklets where machine total == adjudicated total.
- Coverage (share of steps resolved without teacher) at fixed precision; teacher minutes per booklet with vs without assistance (time-and-motion study) - this is the cost proof.
- Measured latency/throughput and RSS on the intended 4-6 core / 16 GB host; orientation, marker, and page-reconciliation accuracy as separate numbers.
- Independent held-out writers; report calibration (ECE/reliability), not only AUROC.

## 4. Throughput and compute cost

Measured (results.md, KARMA_DATA/bakeoff, 6 threads per run.py `--threads 6`, read() wall clock only, excludes model load and DB): ppocr5 = 1.0 s/page; ppocr5+TexTeller = 16.7 s/page median (p95 20.5 s) at ~10.4 lines/page (417 lines / 40 pages), i.e. ~1.5 s per TexTeller line at batch 1. Peak RSS 2.46 GB.

Production per-page work (code): 3 orientation reads (~3.0 s) + TexTeller on answer lines (~15.7 s at bake-off density, since detector output is reused, `processing.py:484-496`) + quality ~0.1 s = ~19 s.

Assumptions: 32 pages/booklet; 6 vCPU worker; CPU-seconds = wall x 6 x 0.7 utilisation (ORT/torch mix, single job thread, idle waits); price USD 0.04 per vCPU-hour on-demand general-purpose x86 (spot ~0.012-0.015); INR ~88/USD; machine-specific speed unknown (bake-off host not recorded).

| Scenario | Wall per booklet (6 vCPU) | CPU-seconds | Cost USD | Cost INR |
|---|---|---|---|---|
| A. all 32 pages carry ~10 answer lines (bake-off density) | ~610 s | ~2,560 | ~0.028 | ~2.5 |
| B. ~60% of pages with answers, ~12 lines, scheme-area filter | ~440 s | ~1,850 | ~0.021 | ~1.8 |
| C. upper bound, 6 cores 100% busy, scenario A | ~610 s | 3,660 | ~0.041 | ~3.6 |
| D. spot pricing, scenario B | ~440 s | ~1,850 | ~0.007 | ~0.6 |

Adding ~2x for idle headroom, storage, DB, retries keeps compute under about INR 10 per booklet. Versus target 45 s median / 90 s p95: scenario A is ~13.5x over (median), so ~80 cores of parallelism per booklet would be needed to hit 45 s, or accept batch/overnight latency (cost per booklet unchanged). Cold start adds the 1.19 GB load plus sha256 over it. Caveat: the vision-marker path is a different cost class: 32 pages at up to 4,784 image tokens each (`vision_marker.py:35`) is roughly 150k input tokens plus scheme/key and a high-effort reply; at an assumed USD 5/M input and USD 25/M output that is on the order of USD 1-1.5 (INR 90-130) per booklet, 30-50x the local compute, plus data egress. Prices are assumptions to be replaced with the current price sheet. Compare any of this against the manual cost figure in the research audit, not against compute: the saving is teacher time, and it only materialises at high coverage with low review effort.

## 5. Recommendations

KEEP: PP-OCRv5 pipeline; TexTeller + latex.py + maths.py + autoscore (as teacher-assist); manifest/sha verification; job durability; bake-off harness (make_pages, score, run) as regression; page_quality.

CUT now: karma_ml/layout/*, TrOCR class and `trocr` registry key + hwr/benchmark default, make_hwr_smoke.py, VLM candidates and their 5 GB weights (archive results first), ML-optional deps pyarrow/pycocotools/onnx, `LAYOUT_NOTE`.

ISOLATE: vision_marker.py (+ `anthropic` dependency, `claude-opus-5-5` default model and beta header `vision_marker.py:33,155`) behind a build flag, never in the pilot image; theory stack into `experimental/`; TexTeller into a separate reader worker process (queue + health) so a 2.5 GB torch process, its thread settings and a hung generate cannot stall the web API; replace the global `_lock`/in-process thread with that worker; add per-inference timeout and a poison-page dead-letter state.

FIX before any real-scan test: add 180 to orientation or decide orientation once cheaply; per-crop try/except around TexTeller; replace asserts; blank-page detection; remove hard-coded drive paths; negative-cache model load failures; tests for merged-line failure on slanted/tight lines; make `_missing_pages` bounded by attempts.

HIGHEST-VALUE NEXT ML STEP (cost-reduction goal): do not chase full handwriting understanding. Order of expected value per unit of risk:
1. Capture/page reconciliation, blank-page and page-count detection, total recalculation and mark-transcription verification: deterministic or tiny models, near-zero error tolerance, and these are the clerical steps that dominate manual re-checking cost. Highest ROI, no accuracy gamble.
2. MCQ and single numeric final answers: closed-set/short-string reading with exact key match; build a dedicated small recogniser (digits/option letters) and measure on real scans. Easiest place to reach 97% precision.
3. Question-number marker and answer-region location accuracy on real scans (the hidden single point of failure for everything else).
4. Then step-wise maths with TexTeller, only after a real-scan, held-out calibration that clears the 0.97 precision/coverage bar; measure teacher minutes saved.
5. Theory evidence retrieval last; needs separate data, models and approval.
Concretely: assemble the 300-500-page consented real-scan set with double marking (section 3) before further model work; every model decision after that is a measurement instead of a guess.
