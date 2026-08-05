FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY . .

# Not root. A dashboard has no reason to run privileged.
RUN useradd --create-home --uid 10001 dashboard && chown -R dashboard /app
USER dashboard

ENV PORT=8050
EXPOSE 8050

# A 200 on / only proves the process is alive; the deploy skill's verification
# step exercises a real callback, which is what actually catches a broken build.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8050')+'/').read()"

# Shell form, so ${PORT} is expanded at runtime: hosts like Render, Railway, and
# Fly assign the port themselves and the container must follow it. Binding
# 0.0.0.0 rather than 127.0.0.1 is what makes it reachable from outside.
#
# Dash callbacks are synchronous: each concurrent callback holds a worker for
# its full duration, so worker count is the real concurrency limit.
CMD gunicorn app:server --bind 0.0.0.0:${PORT:-8050} --workers 4 --timeout 120 --access-logfile -
