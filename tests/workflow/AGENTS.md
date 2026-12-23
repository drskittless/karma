# tests/workflow

Lane B owns acceptance tests for the booklet workflow through the HTTP API.

- `test_demo_a.py` covers scanner release, automatic awards, teacher referral and override, sign-off, and admin publication.
- Use synthetic booklets, scratch databases, and `FakeMarkingService` for Demo A. Reuse the API fixtures in `tests/test_web_api.py`.
- Run `uv run --frozen python -m pytest -q tests/workflow`.
