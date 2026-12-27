FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as an unprivileged user. instance/ holds the SQLite database and the
# generated secret key when DATABASE_URL and SECRET_KEY are not set; mount a
# volume there (-v expense-data:/app/instance) to keep them when the
# container is replaced. There is no VOLUME line on purpose: some hosts
# refuse to build an image that has one.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p instance \
    && chown app:app instance
USER app

ENV PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz', timeout=4)"]

# Bring the database schema up to date, then serve.
# gunicorn reads WEB_CONCURRENCY as it is imported and stops with a traceback
# on anything but a number. A blank value (docker run -e WEB_CONCURRENCY=) is
# dropped here, and any other non-number is refused with one line.
CMD ["sh", "-c", "case \"$WEB_CONCURRENCY\" in '') unset WEB_CONCURRENCY ;; *[!0-9]*) echo \"WEB_CONCURRENCY must be a whole number, not '$WEB_CONCURRENCY'.\" >&2; exit 1 ;; esac; flask --app wsgi db upgrade && exec gunicorn -c gunicorn.conf.py wsgi:app"]
