# Deployment

Stockroom ships as a single Docker image. Production needs three things: **a PostgreSQL
database**, **a few environment variables**, and **HTTPS in front of the app**.

## Configuration

| Variable                      | Required in production | Description                                                      |
| ----------------------------- | :--------------------: | ---------------------------------------------------------------- |
| `ENVIRONMENT`                 |          yes           | Set to `production` to enable the startup safety checks          |
| `DATABASE_URL`                |          yes           | PostgreSQL URL. `postgres://` and `postgresql://` forms are converted automatically |
| `SECRET_KEY`                  |          yes           | Random string of 32+ characters used to sign login tokens        |
| `ADMIN_PASSWORD`              |          yes           | Password of the first admin account (created only if no users exist) |
| `ADMIN_USERNAME`              |           no           | Name of that account (default `admin`)                           |
| `ACCESS_TOKEN_EXPIRE_MINUTES` |           no           | Login lifetime (default `60`)                                    |
| `BCRYPT_ROUNDS`               |           no           | Password hashing cost (default `12`)                             |
| `PORT`                        |           no           | Port to listen on (default `8000`; hosting platforms usually set it) |

Generate a secret key with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

With `ENVIRONMENT=production` the app **refuses to start** if `SECRET_KEY` is the development
default or shorter than 32 characters, or if `ADMIN_PASSWORD` is the placeholder from
`.env.example`. If a deploy crashes at startup, read the log: it says which value to fix.

## Option 1: Docker Compose on your own server

Runs the app and PostgreSQL together.

```bash
cp .env.example .env
# Edit .env: set SECRET_KEY, ADMIN_PASSWORD and POSTGRES_PASSWORD
# (use letters and digits in POSTGRES_PASSWORD; it is placed inside a URL)
docker compose up --build -d
docker compose logs -f app
```

Open `http://localhost:8000` and sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
Data lives in the `pgdata` Docker volume and survives restarts and rebuilds.

For a public server, put a reverse proxy that provides HTTPS in front of port 8000, for example
Caddy (automatic certificates) or nginx with Let's Encrypt. Do not expose plain HTTP to the internet:
login tokens would travel unencrypted.

## Option 2: A hosting platform that builds from your GitHub repository

Platforms such as Render, Railway and Fly.io can build the included `Dockerfile` straight from your
repository. The exact screens differ and free-tier terms change, so check the platform's current
documentation. The steps are the same everywhere:

1. Create a **managed PostgreSQL** database on the platform and copy its connection URL.
2. Create a **web service** from your GitHub repository and choose the Docker runtime.
3. Set the environment variables from the table above: `ENVIRONMENT=production`, `SECRET_KEY`,
   `ADMIN_PASSWORD`, and `DATABASE_URL` (the URL from step 1).
4. Set the health check path to `/api/health`.
5. Deploy, open the URL the platform gives you, and sign in.

**Do not use SQLite on these platforms.** Their container disks are usually temporary, so the
database would be wiped on every redeploy.

## After the first deploy

1. Sign in as the admin and create staff and viewer accounts on the **Users** page.
2. Change the admin password if it was ever shared. The UI has no password page yet; use the API
   docs at `/docs`: authorise with your token, then call `PATCH /api/users/{id}` with
   `{"password": "a-new-long-password"}`.
3. Remove `ADMIN_PASSWORD` from the environment once the account exists. It is only used when the
   users table is empty.

## Demo data

To fill an empty **development** database with sample items and movement history:

```bash
python -m app.seed          # creates users admin / staff / viewer and 24 items
```

The command refuses to run with `ENVIRONMENT=production` unless you pass `--force`. Never seed a
real production database with demo accounts: they use a published password.

## Backups

```bash
# Docker Compose
docker compose exec db pg_dump -U stockroom stockroom > backup-$(date +%F).sql

# Restore into an empty database
docker compose exec -T db psql -U stockroom stockroom < backup-2026-12-01.sql
```

On a managed database, use the platform's automated backups as well.

## Production checklist

- [ ] HTTPS in front of the app
- [ ] `ENVIRONMENT=production`, a random `SECRET_KEY` (32+ characters) and a strong `ADMIN_PASSWORD`
- [ ] PostgreSQL, not SQLite, with backups enabled
- [ ] The `.env` file is **not** committed (it is in `.gitignore`)
- [ ] A rate limit on `/api/auth/token` at the reverse proxy (the app has none built in)
- [ ] Health check pointed at `/api/health`
