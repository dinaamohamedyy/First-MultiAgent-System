---
name: deploy
description: Deploy the dashboard. Use when the user says /deploy, "ship it", "deploy to staging/prod", or asks to release the current build. Runs the pre-deploy gate, then the deploy steps for the target environment.
---

# Deploy

Deploy this Dash dashboard. **Never deploy without the pre-deploy gate
passing.** Confirm the target environment with the user if they did not say one.

## 1. Pre-deploy gate (must all pass)

```bash
ruff format --check .
ruff check .
mypy .
pytest -m "not browser" -q
```

If anything fails, stop and report — do not deploy.

Run the browser layer too before a production deploy, since it is the only thing
that exercises callbacks end to end:

```bash
pytest -m browser -q --headless
```

## 2. Check the server entry point

Dash's built-in server is for development only and must never serve production.
Confirm the WSGI entry point exists and is what gets served — for a standard
layout that is the Flask instance behind the Dash app:

```bash
python -c "from app import server; print(server)"
```

If `debug=True` is set anywhere in the production path, stop. It exposes a
callback debugger and a code-executing console to anyone who reaches the page.

## 3. Deploy

**This project deploys to Render**, configured by `render.yaml` in the repo
root. Render redeploys automatically on every push to the default branch, so in
the normal case deploying means pushing — run the gate above *before* the push,
not after.

```bash
git push origin master
```

Then watch the build at <https://dashboard.render.com>. Do not report a deploy
as done until the service reports Live and step 4 below passes.

To change how it runs — workers, timeout, plan, Python version — edit
`render.yaml` and push; do not reconfigure the service by hand in Render's UI,
or the repo stops describing what is actually running.

### Container path (other hosts)

`render.yaml` does not use the Dockerfile. The image exists for portability to
Fly, Cloud Run, or any container host, and respects `$PORT` the same way:

```bash
docker build -t dashboard:local .
docker run --rm -p 8050:8050 dashboard:local
```

Staging:
```bash
docker build -t dashboard:staging .
docker run -d --name dashboard-staging -p 8050:8050 --restart unless-stopped dashboard:staging
```

Production — require explicit confirmation from the user first:
```bash
docker build -t dashboard:prod .
docker run -d --name dashboard-prod -p 80:8050 --restart unless-stopped dashboard:prod
```

> Registry push and orchestration are host-specific. If this project deploys to
> a registry, ECS, Cloud Run, or a Kubernetes cluster, replace the two `docker
> run` commands above with that platform's apply step — the gate, the image, and
> the verification below are unchanged.

Worker count is the real concurrency limit: Dash callbacks are synchronous, so
every concurrent callback occupies a worker for its full duration. Raise
`--workers` in the Dockerfile if callbacks queue under load.

## 4. Verify

- Load the dashboard and confirm it renders past the loading state, not just
  that the process is up. A Dash app returns HTTP 200 while every callback is
  failing.
- Exercise one real callback — a filter or a date range — and confirm the data
  region updates.
- Tail logs for errors for the first minute:
  ```bash
  docker logs -f --since 1m dashboard-prod
  ```
- Report the deployed image tag, the commit SHA, and the environment.

## Rollback

Containers are replaced, not patched. Roll back by restarting the previous
image tag:

```bash
docker stop dashboard-prod && docker rm dashboard-prod
docker run -d --name dashboard-prod -p 80:8050 --restart unless-stopped dashboard:<previous-tag>
```

Tag every production image with the commit SHA so a previous tag always exists
to roll back to. Report what failed and which tag is now serving.
