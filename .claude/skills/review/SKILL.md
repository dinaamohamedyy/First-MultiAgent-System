---
name: review
description: Fast review of the current dashboard changes. Use when the user says /review, "review my changes", or wants quick feedback before committing. Reads the diff and reports findings by severity, without spinning up the agent team.
---

# Review

The **fast path**: read the current changes and report. Use this when the user
wants feedback in one pass.

This deliberately does not spawn agents. For a full review — design fidelity
checked against the spec, tests actually executed, rework rounds — hand off to
the `tech-lead` agent instead, and say that you're doing so. Do not run both;
two review paths produce two verdicts that can disagree.

Do not rewrite code unless asked.

## Gather the changes

```bash
git status
git diff
git diff --staged
```

If this is not a git repository, the commands above will fail. Don't stop —
review the files the user named, or the most recently modified source files, and
say in your report that you reviewed files rather than a diff.

## What to check

**Dash correctness — the failures that matter most here**
- Per-user state in a module-level global. Dash serves concurrent users from one
  process, so this leaks between them and is invisible in single-threaded
  testing. Treat it as blocking.
- Fat callback bodies. Logic belongs in importable pure functions; a callback
  that computes inline can only be tested through a browser.
- `dcc.Store` `storage_type` that contradicts the intended reload behavior.
- Errors returned as an empty figure instead of a real error state.
- Missing `prevent_initial_call` where a callback must not fire on load.
- A callback per item where pattern-matching (`MATCH`, `ALL`) belongs.

**Data**
- Timeout and bounded retry on every external call; no swallowed errors.
- Caching with an explicit invalidation rule.
- Only the columns and rows the browser will actually display.

**Accessibility**
- Keyboard reachable with visible focus; semantic components before `aria-*`.
- A text alternative for every `dcc.Graph` — an SVG chart conveys nothing to a
  screen reader on its own.
- Meaning never carried by color alone.

**General**
- Type hints on public functions; would `mypy` pass?
- Tokens from `assets/` CSS rather than hex scattered through `style=` dicts.
- New behavior covered by a test at the cheapest layer that catches it.

## Output

Group findings as **Blocking / Should fix / Nit**, each with file:line, the
problem in one sentence, and the concrete fix. End with a verdict: approve,
approve-with-nits, or request-changes. Be direct and specific; skip praise.
