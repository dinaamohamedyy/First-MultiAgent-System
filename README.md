# First Multi-Agent System

A Plotly Dash revenue dashboard, built and reviewed by a five-agent Claude Code
team. The dashboard is the product; `.claude/` is the team that builds it.

## Run it locally

You need Python 3.10 or newer.

```bash
python -m venv .venv
```

Activate the environment — Windows:

```bash
.venv\Scripts\activate
```

macOS or Linux:

```bash
source .venv/bin/activate
```

Install and run:

```bash
pip install -r requirements.txt
```

```bash
python app.py
```

Open <http://localhost:8050>.

> `python app.py` runs Dash's development server with `debug=True`. It is for
> local work only — it exposes a console that executes code. Production uses
> gunicorn, which is what `render.yaml` starts.

## Run the tests

Install the development dependencies first:

```bash
pip install -r requirements-dev.txt
```

Then, to run the browser layer, upgrade selenium past the pin `dash[testing]`
carries:

```bash
pip install --upgrade "selenium>=4.20"
```

That second step is deliberate and separate. `dash[testing]` pins
`selenium<=4.2.0`, which predates Selenium Manager and needs a chromedriver you
install and version-match by hand. On 4.20+ the driver is fetched for you. The
two cannot go in one file — pip and uv both refuse the pair.

The fast layer — 214 tests, about two seconds, no browser:

```bash
pytest -m "not browser" -q
```

The browser layer — 10 tests, about 80 seconds, drives real Chrome:

```bash
pytest -m browser -q --headless
```

The browser tests need Chrome installed. `selenium>=4.20` downloads a matching
chromedriver itself, so there is nothing to install by hand.

Headless Chrome does not move focus on a synthetic Tab keystroke, so the
focus-order test asserts document order instead. Confirming real focus traversal
needs a headed run.

## Deploy

Deployed on **Vercel**, from this repo. Import the repository in Vercel and it
configures itself — there is no build or start command to enter. Every push to
`main` redeploys.

What Vercel does with this repo, and why each piece is shaped the way it is:

- **Dependencies come from `pyproject.toml`, not `requirements.txt`.** Vercel
  builds with `uv`, which prefers `pyproject.toml` and ignores the requirements
  file entirely.
- **`uv lock` resolves every dependency group declared in `pyproject.toml`,
  including optional ones.** This is why dev and test dependencies live in
  `requirements-dev.txt` instead: a conflict between two dev tools would
  otherwise fail the production build, which is exactly what happened once.
- **`.python-version` selects Python 3.13.** Vercel supports 3.12, 3.13, 3.14.
- **The entrypoint is auto-detected**: the top-level `app` in `app.py`. That
  works because `Dash.__call__` proxies to the underlying Flask app, so the Dash
  object is itself a valid WSGI application.
- **`gunicorn` is unused here.** Vercel is serverless and runs no WSGI server of
  its own. It stays declared for the Docker and Render paths below.

Because it is serverless, a request arriving after an idle period pays a cold
start. There is no always-on process to keep warm.

### If the deploy fails

- **`Failed to run "uv lock"`** — two declared dependencies cannot both be
  satisfied. The error text names the conflicting pair; read it from the bottom
  up, where the conclusion is. Check nothing dev-only has crept into
  `pyproject.toml`.
- **Bundle size** — pandas, plotly, dash, and numpy are large, and Vercel caps
  uncompressed function size. The fix is an `excludeFiles` glob under
  `functions` in a `vercel.json`, dropping `tests/`, `design/`, and `.claude/`.
  Do **not** exclude `assets/` — Dash serves the stylesheet from there.
- **A Python version error** — delete `.python-version` to fall back to Vercel's
  default.

### Other hosts

`render.yaml` and the `Dockerfile` are kept for portability and are both unused
by Vercel. Each runs gunicorn bound to `0.0.0.0` on `$PORT`, which is what makes
a container reachable from outside — binding `127.0.0.1` is the usual cause of
"no open ports detected" on a deploy that otherwise succeeded.

## Project layout

| Path | What it is |
|---|---|
| `app.py` | Dash entry point. Callbacks stay thin and delegate to `transforms.py`. |
| `transforms.py` | Pure functions — no Dash, no network, no globals. Most tests live against these. |
| `data.py` | Loading and validation. Raises `DataUnavailable` rather than returning empty, so "no data" and "broken" stay distinguishable. |
| `theme.py` | The shared Plotly template, so no chart styles itself. |
| `assets/style.css` | Design tokens, light and dark. Dash serves this folder automatically. |
| `design/` | The design spec the dashboard is built against. |
| `tests/` | Fast tests plus a `browser`-marked layer. |
| `.claude/` | The agent team, skills, and hooks. |

## The agent team

Five agents in `.claude/agents/`, in two layers:

```
tech-manager          frames the request, reviews the whole result
  └── tech-lead       assigns work, reviews it, sends it back for rework
        ├── ux-designer     designs it       → writes design/ only
        ├── dashboard-dev   builds it        → writes source and assets/
        └── dashboard-qa    tests it         → writes tests/ only
```

Those write lanes are enforced by a `PreToolUse` hook in
`.claude/hooks/enforce_write_lanes.py`, not just requested in the prompts — the
hook reads which agent is calling and denies writes outside its lane.

Three skills are available as slash commands: `/review` for a fast review
without spawning agents, `/test` to run the suite, and `/deploy` for the
pre-deploy gate.
