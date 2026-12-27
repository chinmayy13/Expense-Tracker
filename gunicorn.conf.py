"""Gunicorn settings for production. Run with `gunicorn -c gunicorn.conf.py wsgi:app`."""

import os

from dotenv import load_dotenv

# Read a local .env file here too, so the settings below can come from it.
# Variables that are already set in the environment win.
load_dotenv()

# Hosting platforms pass the port to listen on in PORT.
bind = f"0.0.0.0:{os.environ.get('PORT') or '8000'}"


def count(name: str, default: int) -> int:
    """Read a whole number from the environment. Blank means the default."""
    value = (os.environ.get(name) or "").strip()
    if not value:
        return default
    if not value.isdecimal() or int(value) < 1:
        raise SystemExit(f"{name} must be a whole number of 1 or more, not {value!r}.")
    return int(value)


# A few threaded workers suit a small, database-bound app. Rate limits are
# counted per worker unless RATELIMIT_STORAGE_URI points at a shared store.
workers = count("WEB_CONCURRENCY", 2)
threads = count("GUNICORN_THREADS", 4)

timeout = 30
graceful_timeout = 30
keepalive = 5

# Recycle workers now and then so a slow leak never builds up.
max_requests = 1000
max_requests_jitter = 100

# Log to the console, where every hosting platform collects it.
accesslog = "-"
errorlog = "-"

# Keep worker heartbeat files in memory: on some container filesystems the
# default location is slow enough to get healthy workers killed.
if os.path.isdir("/dev/shm"):  # noqa: S108
    worker_tmp_dir = "/dev/shm"  # noqa: S108

# The control socket (for the gunicornc tool) is not used, and its default
# location needs a writable home directory, which containers often lack.
control_socket_disable = True
