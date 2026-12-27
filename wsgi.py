"""WSGI entry point: `gunicorn wsgi:app` in production, `flask run` locally."""

from dotenv import load_dotenv

# Settings in a local .env file are read before the app is configured.
# Variables that are already set in the environment win.
load_dotenv()

from app import create_app  # noqa: E402

app = create_app()
