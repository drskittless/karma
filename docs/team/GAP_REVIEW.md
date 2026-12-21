# Phase 1 → Phase 2 setup gap review

Read-only review of `restructure/phase1` before the S1–S14 plan was executed. The code paths below were checked against the handover docs and then addressed in the local setup.

## Lane ownership and imports

- `karma_web/autoscore.py` imports `karma.marking.scheme`, `karma.scoring.maths`, and `karma_web.processing`; it is Lane B workflow code and consumes Lane A's `verify_step`/`Status` surface. `karma/scoring/latex.py` imports the parser limits and `Unsupported` from `karma/scoring/maths.py`; both remain Lane A.
- `karma_web/shadow_store.py` imports `karma.scoring.shadow.ShadowLog` and `karma.scoring.maths`; Lane A owns the core scoring module, Lane B owns the persistence adapter. Keep the imported core API stable and request a contract/API change if both need edits.
- `tests/test_scoring.py` is Lane A. `tests/test_autoscore.py` is Lane B and tests the workflow consumer against the stable scoring API. `tests/test_maths_stage.py`, `tests/test_texteller_reader.py`, and `tests/conftest.py` cross lane code/fixtures and are integrator-owned.

## Contract and Demo A adapter

- `karma/marking/scheme.py` stores integer ticks and a `Fraction` tick size. Adapter marks must use `scheme.marks(step.ticks)`, preserving exact fractions.
- Scheme steps expose prerequisites, `carry_forward`, `check_result`, and `check_method`; the contract now preserves prerequisites, carry-forward, accepted check values and check method. `choice` maps to `mcq`; ambiguous kinds require an explicit mapping and fail closed.
- A `MarkRequest` contains exactly one selected option. Multiple-option questions carry an `or_group` and always route to teacher.
- `processing.answer_areas()` identifies a current page/revision and normalized region box. The Lane B request builder must read the corresponding `DocumentPage.view_sha` using `karma_web.storage.read`, crop that oriented page by the region box, encode the crop as PNG, and pass those bytes to the adapter. The frozen `SchemeAdapter` intentionally accepts the workflow-resolved crop and does not import web/storage code.

## Shared writers

The original lists did not give explicit single writers to `karma_web/config.py`, dependency manifests/lockfiles, `karma/paths.py`, `.gitignore`, shared fixtures and cross-lane tests. OWNERSHIP now assigns environment/config, dependency files, paths, fixtures, context/tooling and shared tests to the integrator. Each lane owns only its scoped implementation and lane-specific tests.

## CI realism

- `karma_ml/hwr/recognizers.py` imports `onnxruntime`, `torch` and `torchvision` inside reader functions. Tests use stubs; absent weights should not block the non-model path.
- Phase 1 uses requirements files while `pyproject.toml` had no runtime deps and a self-referencing dev extra; no `uv.lock` existed. The setup moved runtime pins into project metadata and separated optional model packages from dev dependencies. Lock resolution required PyPI access; the generated lock is reviewed in S9.
- CI installs Python 3.12 and locked dependencies without private model weights. Backend tests, research tests, scratch-DB migration round-trip, frontend typecheck/test/build, context and forbidden-file checks are shared with the local scripts.

## Codex and timeline

- Current official Codex documentation confirms root-to-current-directory AGENTS.md discovery, project custom agents as standalone `.codex/agents/*.toml` files, and HTTP MCP bearer tokens via `bearer_token_env_var`. Lane B's plan gate is a conversational wait for the explicit `approved` reply; Codex tool approval is a separate control.
- The critical path is contract/adapter → B-4 → X-1 (also waiting for A-2 and A-4) → X-2. GT-1 starts at setup and GT-2 must be complete before measured results; synthetic data does not substitute for ground truth.
