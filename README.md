# Expense Tracker

A small web app for tracking what you spend: log expenses, set a monthly
limit for each category, and see where each month's money went.

Built with Flask. Runs on SQLite with no configuration, or on PostgreSQL in
production.

![Dashboard](docs/screenshots/dashboard-light.png)

| Dark theme | Reports | Phone |
| --- | --- | --- |
| ![Dashboard in the dark theme](docs/screenshots/dashboard-dark.png) | ![Reports](docs/screenshots/reports-dark.png) | <img src="docs/screenshots/mobile-light.png" alt="Dashboard on a phone" width="220"> |

More screenshots: [expenses](docs/screenshots/expenses.png),
[budgets](docs/screenshots/budgets.png), [login](docs/screenshots/login.png).

## Features

- Dashboard for any month: total so far, comparison with the same days of
  the previous month, spending per day, breakdown by category, largest and
  recurring expenses.
- Expenses grouped by day, with filters for month and category, search,
  paging and CSV export.
- Budgets per category, with a warning at 80% and when you go over.
- Reports over the last 3, 6 or 12 months.
- Accounts: each person sees only their own data. Change your password or
  delete your account and everything in it.
- Sample data you can load to look around, and remove with one click.
- Light and dark themes, a layout that works on a phone, and keyboard
  shortcuts (`N` adds an expense, `/` jumps to search).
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

The database is a SQLite file at `instance/expenses.db`.

Data from the earlier prototype of this project is not carried over: the
tables changed, and `instance/expenses.db` is no longer kept in the
repository. If you have a copy you changed locally, move it aside before
pulling.

## Configuration

Settings are environment variables. Locally you can put them in a `.env` file
(copy [`.env.example`](.env.example)); on a host, set them in its dashboard.

| Variable | Default | What it does |
| --- | --- | --- |
| `SECRET_KEY` | generated in `instance/` | Signs the session cookie. **Set this in production.** |
| `DATABASE_URL` | SQLite file in `instance/` | Database to use. `postgres://` and `postgresql://` URLs both work. |
| `APP_TIMEZONE` | `UTC` | Decides what "today" and "this month" mean, e.g. `Asia/Kolkata`. |
| `CURRENCY_SYMBOL` | `₹` | Shown before every amount, as written: `"CHF "` keeps its space. Rupees get Indian digit grouping. |
| `ALLOW_SIGNUP` | `true` | Set to `false` to stop new accounts being created. Any other value is an error. |
| `TRUSTED_PROXIES` | `1` | Reverse proxies in front of the app. Use `0` if it is reached directly. |
| `RATELIMIT_STORAGE_URI` | `memory://` | Where login-attempt counters live. Use Redis (`redis://host:6379/0`) to share them between workers. |
| `WEB_CONCURRENCY` | `2` | Gunicorn worker processes. |
| `GUNICORN_THREADS` | `4` | Threads per worker. |

## Deploy

The app is a standard WSGI app served by Gunicorn. On start it brings the
database schema up to date and then serves:

```bash
flask --app wsgi db upgrade && gunicorn -c gunicorn.conf.py wsgi:app
```

A health check is available at `/healthz`.

### Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/chinmayy13/Expense-Tracker)

[`render.yaml`](render.yaml) describes a web service and a PostgreSQL
database in Render's Oregon region, with a generated `SECRET_KEY`. Use the
button, or:

1. In the Render dashboard choose **New > Blueprint**.
2. Click **Connect** next to this repository and link the `main` branch.
3. Review the two resources and click **Deploy Blueprint**.

For your own copy, set `region` (in both places) and `APP_TIMEZONE` in
`render.yaml` first. The region cannot be changed once the resources exist;
Singapore is the closest one to India.

The file asks for Render's free plans. As of December 2026, a free web
service sleeps after 15 minutes without traffic and takes about a minute to
wake. A free PostgreSQL database expires 30 days after it is created, and
Render deletes it 14 days later unless you move it to a paid plan. A
workspace can have one free database.

### Docker

With PostgreSQL, using [`compose.yaml`](compose.yaml):

```bash
echo "SECRET_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')" >> .env
docker compose up --build -d
```

The app is then on port 8000 of that machine only (`127.0.0.1`). Put a reverse
proxy that terminates HTTPS in front of it (Caddy, nginx, Traefik). To serve
the port to the network directly instead, with no proxy, add
`BIND_ADDRESS=0.0.0.0` and `TRUSTED_PROXIES=0` to `.env`. A proxy that runs in
Docker itself should join this Compose project's network and forward to
`web:8000`; leave `TRUSTED_PROXIES` at `1` for that.

If you set `POSTGRES_PASSWORD`, use only letters, digits, `-` and `_`: it is
placed in a database URL as it is.

As a single container with SQLite, keeping the data in a volume:

```bash
docker build -t expense-tracker .
docker run -d -p 127.0.0.1:8000:8000 -v expense-data:/app/instance expense-tracker
```

That publishes the port to the machine itself, for a reverse proxy running on
it. To serve the port to the network directly, with no proxy, use
`-p 8000:8000 -e TRUSTED_PROXIES=0`.

### Other hosts

A host that runs a [`Procfile`](Procfile) or builds a
[`Dockerfile`](Dockerfile) can run the app as it is. When both are present
some hosts pick the `Dockerfile`. Set `SECRET_KEY` and `DATABASE_URL` either
way.

### Production checklist

- Set `SECRET_KEY`. Without it a key is generated in `instance/`, which most
  hosts wipe on every deploy, signing everyone out.
- Use PostgreSQL, or keep `instance/` on a persistent disk. On a host with a
  temporary filesystem the SQLite file is lost on every deploy.
- Serve it over HTTPS. The session cookie is marked `Secure` and HSTS is sent
  whenever a request arrives over HTTPS.
- Set `TRUSTED_PROXIES` to the number of proxies in front of the app, so rate
  limits see the visitor's address and not the proxy's.
- Back up the database.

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

GitHub Actions runs the tests, the linter and a migration check on every push
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

### Layout

```text
app/
  __init__.py     application factory, security headers, error pages
  config.py       settings from environment variables
  models.py       User, Expense, Budget
  forms.py        form validation
  auth.py         log in, sign up, account
  main.py         dashboard, expenses, budgets, reports
  stats.py        the queries behind the numbers
  utils.py        months, money formatting, safe redirects
  sample_data.py  demo data
  templates/      Jinja templates
  static/         CSS, JavaScript, fonts, icons
migrations/       database migrations (Alembic)
tests/            pytest suite
```

### Security notes

- Passwords are hashed with scrypt; money is stored as whole paise or cents,
  never floats.
- Changing your password signs every other device out.
- Every form is protected against CSRF, and logging out is a POST.
- A strict Content Security Policy allows no inline scripts or styles and no
  third-party hosts: fonts and icons are served by the app itself.
- Log in and sign up are rate limited.
- Each query is scoped to the signed-in user; another person's expense
  returns a 404.
- Redirects after login only go to pages on this site.
- CSV exports are guarded against spreadsheet formula injection.

## Credits

- Fonts: [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) and
  [Geist Mono](https://github.com/vercel/geist-font), both under the SIL Open
  Font License. Licence texts are in `app/static/fonts/`.
- Icons: [Lucide](https://lucide.dev), ISC licence, in `app/static/img/`.
