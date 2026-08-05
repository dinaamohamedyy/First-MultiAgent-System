---
name: test
description: Run the dashboard's test suite. Use when the user says /test, "run the tests", or asks whether things pass. Runs the fast layers by default; slow browser tests only when asked.
---

# Test

Run the project's tests and report results clearly.

## Default (fast, deterministic)

Excludes the browser layer, which needs a webdriver and is slow:

```bash
pytest -m "not browser" -q
```

## Targeted

```bash
pytest -k "<expression>" -q          # tests matching an expression
pytest tests/test_callbacks.py       # a single file
```

## Browser layer (slow — needs Chrome + chromedriver)

Only when the user asks, or when verifying an interaction change:

```bash
pytest -m browser -q --headless
```

`dash.testing` drives a real browser through the `dash_duo` fixture. It needs
`dash[testing]` installed and a matching chromedriver on PATH. If a run fails to
start, check that first — a webdriver mismatch looks like a test failure but is
an environment problem, and reporting it as a product failure is wrong.

## Everything

```bash
pytest -q
```

## With coverage

```bash
pytest -m "not browser" --cov=. --cov-report=term-missing -q
```

## Reporting

State how many passed, failed, and were skipped, and say which layers ran —
"passing" means something different with the browser tests excluded, so name
what was excluded. For failures, show the test name and the exact failing
assertion or error. Never describe the suite as passing unless it actually did.
