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

Install the development extras first:

```bash
pip install -e ".[dev]"
```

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

## Deploy to Render

The repo contains a `render.yaml`, so Render can configure the service itself.

1. Go to <https://dashboard.render.com/blueprints> and click **New Blueprint
   Instance**.
2. Connect your GitHub account and pick this repository.
3. Render reads `render.yaml` and shows a service called `revenue-dashboard`.
   Click **Apply**.
4. The first build takes a few minutes — pandas and plotly are large.

Every push to the default branch redeploys automatically.

**The free plan sleeps after about 15 minutes of no traffic.** The next visit
takes roughly 30 seconds to wake it. That is the plan working as intended, not a
broken deploy.

### If the deploy fails

- **"No open ports detected"** — the app bound to the wrong address. The start
  command in `render.yaml` binds `0.0.0.0`, not `127.0.0.1`, which is what makes
  it reachable from outside the container.
- **A Python version error during build** — delete `.python-version` and redeploy
  to let Render choose its own default.
- **The build is killed partway through** — the free plan has 512 MB of RAM.
  `--preload` in the start command exists so the two workers share one copy of
  pandas and plotly in memory rather than loading it twice.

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
