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

EXPOSE 8050

# A 200 on / only proves the process is alive; the deploy skill's verification
# step exercises a real callback, which is what actually catches a broken build.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8050/').read()"

# Dash callbacks are synchronous: each concurrent callback holds a worker for
# its full duration, so worker count is the real concurrency limit.
CMD ["gunicorn", "app:server", "--bind", "0.0.0.0:8050", "--workers", "4", "--timeout", "120", "--access-logfile", "-"]
