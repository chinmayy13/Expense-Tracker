# Expense Tracker

A web app for tracking what you spend. Log expenses, set a monthly limit for
each category, and see where each month's money went.

Live at <https://expense-tracker-bqzq.onrender.com>. It runs on Render's free
plan, so the first page can take about a minute to load if the app has been
idle for 15 minutes.

![Dashboard](docs/screenshots/dashboard-light.png)

| Dark theme | Reports | Phone |
| --- | --- | --- |
| ![Dashboard in the dark theme](docs/screenshots/dashboard-dark.png) | ![Reports](docs/screenshots/reports-dark.png) | <img src="docs/screenshots/mobile-light.png" alt="Dashboard on a phone" width="220"> |

More screenshots: [expenses](docs/screenshots/expenses.png),
[budgets](docs/screenshots/budgets.png), [login](docs/screenshots/login.png).

## Features

- The dashboard shows one month: the total, spending per day and by category,
  the largest and recurring expenses, and how the total compares with the same
  days of the previous month.
- Expenses are grouped by day. Filter them by month and category, search, or
  export them to CSV.
- Budgets warn you at 80% of a category's limit, and again when you go over.
- Reports over the last 3, 6 or 12 months.
- Each person sees only their own data, and can delete their account and
  everything in it.
- Sample data to look around with, which you can remove afterwards.
- Light and dark themes, and a layout for phones. `N` adds an expense and `/`
  jumps to search.
- Every page works without JavaScript; charts fall back to tables.

## Run it locally

You need Python 3.11 or newer.

```bash
git clone https://github.com/chinmayy13/Expense-Tracker.git
cd Expense-Tracker
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app wsgi db upgrade
flask --app wsgi run --debug
```

Open <http://127.0.0.1:5000>, create an account, and choose **Load sample
data** if you want something to look at. If port 5000 is taken (AirPlay uses
it on macOS), add `--port 5001`.

The database is a SQLite file at `instance/expenses.db`. Data from the old
prototype is not migrated, so if you have a copy of that file with your own
changes, move it aside before pulling.

## Configuration

Settings are environment variables. Locally, copy
[`.env.example`](.env.example) to `.env`; the comments in it explain each one.

| Variable | Default | What it does |
| --- | --- | --- |
| `SECRET_KEY` | generated in `instance/` | Signs the session cookie. **Set this in production.** |
| `DATABASE_URL` | SQLite file in `instance/` | Database to use. `postgres://` and `postgresql://` URLs both work. |
| `APP_TIMEZONE` | `UTC` | Decides what "today" and "this month" mean, e.g. `Asia/Kolkata`. |
| `CURRENCY_SYMBOL` | `₹` | Shown before every amount, as written: `"CHF "` keeps its space. Rupees get Indian digit grouping. |
| `ALLOW_SIGNUP` | `true` | Set to `false` to stop new accounts being created. Any other value is an error. |
| `TRUSTED_PROXIES` | `1` | Reverse proxies in front of the app. Use `0` if it is reached directly. |
| `CLIENT_IP_HEADER` | none | Header with the visitor's address, for rate limits: `CF-Connecting-IP` behind Cloudflare. Only set it if visitors cannot send it themselves. |
| `RATELIMIT_STORAGE_URI` | `memory://` | Where login-attempt counters live. Use Redis (`redis://host:6379/0`) to share them between workers. |
| `WEB_CONCURRENCY` | `2` | Gunicorn worker processes. |
| `GUNICORN_THREADS` | `4` | Threads per worker. |

## Deploy

This updates the database schema, then starts Gunicorn:

```bash
flask --app wsgi db upgrade && gunicorn -c gunicorn.conf.py wsgi:app
```

A host that runs a [`Procfile`](Procfile) or builds a
[`Dockerfile`](Dockerfile) can run the app as it is; with both present, some
hosts pick the `Dockerfile`. The health check is at `/healthz`.

Set `SECRET_KEY`, and use PostgreSQL unless `instance/` is on a persistent
disk. Most hosts wipe that folder on every deploy, which deletes the SQLite
file and the generated key, and losing the key signs everyone out.

Serve it over HTTPS. The session cookie is marked `Secure` and HSTS is sent
whenever a request arrives over HTTPS. Set `TRUSTED_PROXIES` to the number of
proxies in front of the app, so rate limits see the visitor's address and not
the proxy's.

### Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/chinmayy13/Expense-Tracker)

[`render.yaml`](render.yaml) creates a web service and a PostgreSQL database
in Oregon, both on free plans, and generates `SECRET_KEY`. Use the button, or
choose **New > Blueprint** in the Render dashboard, connect this repository
and click **Deploy Blueprint**.

For your own copy, set `region` (in both places) and `APP_TIMEZONE` in
`render.yaml` first. The region cannot be changed once the resources exist;
Singapore is the closest one to India.

As of December 2026, a free PostgreSQL database has no backups and expires 30
days after it is created. Render deletes it 14 days later unless you move it
to a paid plan. A workspace can have one free database.

### Docker

With PostgreSQL:

```bash
echo "SECRET_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')" >> .env
docker compose up --build -d
```

The app listens on `127.0.0.1:8000`, for a reverse proxy on the same machine
that handles HTTPS. The comments in [`compose.yaml`](compose.yaml) cover
running without a proxy, a proxy that is itself in Docker, and the characters
`POSTGRES_PASSWORD` can contain.

As a single container with SQLite, keeping the data in a volume:

```bash
docker build -t expense-tracker .
docker run -d -p 127.0.0.1:8000:8000 -v expense-data:/app/instance expense-tracker
```

Without a proxy, use `-p 8000:8000 -e TRUSTED_PROXIES=0`.

## Development

```bash
pip install -r requirements-dev.txt
pytest
ruff check . && ruff format --check .
```

After changing a model, create a migration and review it before committing:

```bash
flask --app wsgi db migrate -m "describe the change"
```

[GitHub Actions](.github/workflows/ci.yml) runs the tests, the linter and a
migration check on every push.

The pages are in `app/main.py` and `app/auth.py`, and the queries behind the
numbers are in `app/stats.py`. Money is stored as whole paise or cents, never
floats.

## Security

Passwords are hashed with scrypt, and changing yours signs every other device
out. Log in and sign up are rate limited. Every form is protected against
CSRF, including the log out button, and each query is scoped to the signed-in
user, so another person's expense returns a 404.

The Content Security Policy allows no inline scripts or styles and no
third-party hosts, so the app serves its own fonts and icons. Redirects after
login only go to pages on this site, and CSV exports are guarded against
spreadsheet formula injection.

## Credits

- Fonts: [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) and
  [Geist Mono](https://github.com/vercel/geist-font), both under the SIL Open
  Font License. Licence texts are in `app/static/fonts/`.
- Icons: [Lucide](https://lucide.dev), ISC licence, in `app/static/img/`.
