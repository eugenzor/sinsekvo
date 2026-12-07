"""The real end-to-end agent session: a harness run as ``python -m tests.smoke``.

Nothing here is collected by pytest. The deterministic parts are covered by
unit tests in ``tests/unit/test_smoke_*.py``; the session itself needs an
authenticated Claude Code and the real OpenSpec, and consumes model usage.
"""
