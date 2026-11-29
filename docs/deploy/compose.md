# Running SOPDS with Docker Compose

**English** | [Русский](compose.ru.md)

The root `docker-compose.yml` starts PostgreSQL 18, a one-shot `init` job, the `web` server and the
`scanner`. It builds the image from `docker/Dockerfile` (tag `sopds:local`). It is meant for a single
host, a home server or local evaluation. For a cluster see [kubernetes.md](kubernetes.md).

## Services

| Service | What it does |
|---------|--------------|
| `db` | `postgres:18`, data in the named volume `pgdata`, published on `127.0.0.1:${DB_HOST_PORT:-5432}` only |
| `init` | `python manage.py sopds_init`: migrations, genres, admin user, base settings; exits when done (`restart: "no"`) |
| `web` | gunicorn on port 8001 (published as `8001:8001`), starts after `init` completed successfully |
| `scanner` | `python manage.py sopds_scanner start`, starts after `init` completed successfully |

The Telegram bot is not part of the compose file, see [Telegram bot](#telegram-bot).

## Prerequisites

- Docker with the Compose plugin.
- A directory with books. It is mounted **read-only** at `/library`; the containers run as uid/gid 1000,
  so the files must be readable by that user (world-readable is enough).

## First start

```bash
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
export LIBRARY_PATH=/path/to/your/books      # default: ./library
docker compose up -d --build
docker compose ps
```

`SECRET_KEY` is mandatory (compose refuses to start without it). Keep it stable: put the variables in a
`.env` file next to `docker-compose.yml` (compose reads it automatically; do not commit it) so that
restarts and upgrades use the same value.

Variables read by the compose file:

| Variable | Default | Meaning |
|----------|---------|---------|
| `SECRET_KEY` | required | Django secret key |
| `LIBRARY_PATH` | `./library` | host directory mounted at `/library` (read-only) |
| `POSTGRES_PASSWORD` | `sopds` | password of the `sopds` role (used by `db` and as `DB_PASS`) |
| `DB_HOST_PORT` | `5432` | host port of PostgreSQL (bound to 127.0.0.1) |
| `TIME_ZONE` | `UTC` | time zone, also for the scan schedule |
| `SOPDS_LANGUAGE` | `ru-RU` | UI language (`ru-RU` or `en-US`), applied once by `sopds_init` |
| `SOPDS_INPX_ENABLE` | `True` | use INPX indexes, applied once by `sopds_init` |
| `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS` | `admin` / `admin@localhost` / `admin` | first administrator |

Other environment variables from the [README](../../README.md#configuration) (`ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS`, `SOPDS_SITE_URL`, `LOG_LEVEL`, ...) are not forwarded by the compose file. To use
them add the lines to the `x-sopds-env` block of `docker-compose.yml`.

Open <http://localhost:8001/> (web UI) and <http://localhost:8001/opds/> (OPDS). The site is protected by
authentication by default (`SOPDS_AUTH`); log in with the administrator below.

## First administrator

`sopds_init` creates the user from `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS` only if a user with
that name does not exist yet; it never changes an existing user. The defaults (`admin` / `admin`) are for
local trials. Set your own values before the first start, or change the password afterwards:

```bash
docker compose exec web python manage.py changepassword admin
```

More users are added in `http://localhost:8001/admin/`. If you publish the port outside your network, put a TLS
reverse proxy in front and set `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` (see above).

## Scanning the library

Runtime settings are stored in the database and edited in `/admin/` (section CONSTANCE) or with
`sopds_util`. The scanner re-reads them every 10 minutes.

- **Schedule.** `SOPDS_SCAN_SHED_MIN`, `SOPDS_SCAN_SHED_HOUR`, `SOPDS_SCAN_SHED_DAY`, `SOPDS_SCAN_SHED_DOW` use
  cron syntax. The defaults are minute `0`, hour `03`, day `10`, day of week `*`, which means **once a month, on
  the 10th at 03:00**. For a nightly scan:

  ```bash
  docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_SHED_DAY '*'
  ```

- **Scan now.** Set the flag; the scanner picks it up within 10 minutes, starts a scan and resets the flag:

  ```bash
  docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_START_DIRECTLY True
  docker compose logs -f scanner
  ```

  The same flag is in `/admin/` under CONSTANCE, 1. General Options.
- **One-off scan** in a separate container: `docker compose run --rm scanner python manage.py sopds_scanner scan --verbose`.
- Useful settings: `SOPDS_BOOK_EXTENSIONS`, `SOPDS_INPX_ENABLE` (read metadata from `.inpx` instead of opening every
  archive; note that the annotations are then empty unless `SOPDS_INPX_FILL_ANNOTATIONS=true` is added to `x-sopds-env`
  or `sopds_util fill_annotations` is run), `SOPDS_DELETE_LOGICAL`, `SOPDS_DOUBLES_HIDE`.
- Collection statistics: `docker compose exec scanner python manage.py sopds_util info`.

## Telegram bot

Create a bot with [@BotFather](https://t.me/botfather) and add a service to `docker-compose.yml`
(only one bot process may poll per token, otherwise Telegram answers `409 Conflict`):

```yaml
  telebot:
    <<: *sopds
    command: ["python", "manage.py", "sopds_telebot", "start"]
    environment:
      <<: *sopds-env
      TELEGRAM_BOT_TOKEN: ${TELEGRAM_BOT_TOKEN:?set TELEGRAM_BOT_TOKEN}
    healthcheck:
      disable: true
    depends_on:
      init:
        condition: service_completed_successfully
    restart: unless-stopped
```

Put `TELEGRAM_BOT_TOKEN` in `.env`. The bot is open to every Telegram user (there is no bot authentication);
file delivery is limited by `SOPDS_TELEBOT_FILES_PER_MIN` per chat, and files over 50 MB are sent as a link
built from `SOPDS_TELEBOT_SITE_URL` (default: env `SOPDS_SITE_URL`).

## Upgrades

```bash
git pull
docker compose build
docker compose run --rm init        # applies new migrations (idempotent)
docker compose up -d
```

Take a backup first when the release contains migrations (see below). Migrations are forward-only; to go back,
restore the dump and rebuild the older revision.

## Backups

All state is in PostgreSQL (the library is read-only and lives on the host). Dump to a file inside the
container, then copy it out, so that a truncated stream cannot produce a silently broken backup:

```bash
docker compose exec db pg_dump -Fc -U sopds -f /tmp/sopds.dump sopds
docker compose exec db pg_restore --list /tmp/sopds.dump > /dev/null && echo dump-ok
docker compose cp db:/tmp/sopds.dump ./sopds-$(date +%F).dump
docker compose exec db rm /tmp/sopds.dump
```

Restore into an empty database (stop the writers first):

```bash
docker compose stop web scanner
docker compose cp ./sopds-2026-01-01.dump db:/tmp/sopds.dump
docker compose exec db pg_restore --no-owner --role=sopds --clean --if-exists -U sopds -d sopds /tmp/sopds.dump
docker compose exec db psql -U sopds -d sopds -c 'ANALYZE'
docker compose run --rm init
docker compose up -d
```

Run `ANALYZE` after every restore, otherwise the planner has no statistics and searches are slow. Also back up
your `.env` (it holds `SECRET_KEY`).

## Troubleshooting

| Symptom | Check |
|---------|-------|
| `required variable SECRET_KEY is missing a value` | export `SECRET_KEY` or put it in `.env` |
| `init` exits with an error, `web` never starts | `docker compose logs init` (database unreachable, wrong `POSTGRES_PASSWORD` for an existing `pgdata` volume, migration error) |
| Wrong database password after changing `POSTGRES_PASSWORD` | the role password is set only when the volume is created; change it with `ALTER ROLE` or remove the volume (this deletes the data) |
| Library is empty after a scan | `docker compose exec scanner ls /library`; the files must be readable by uid 1000; check `SOPDS_ROOT_LIB` in `/admin/` (it is stored in the database on the first `init` and compose sets `/library`) |
| No scan happens | the default schedule is monthly (see above); use `SOPDS_SCAN_START_DIRECTLY` and watch `docker compose logs scanner` |
| Forms in `/admin/` fail with CSRF errors behind a proxy | set `CSRF_TRUSTED_ORIGINS=https://your.host` and `ALLOWED_HOSTS` in `x-sopds-env` |
| `400 Bad Request` behind a proxy | the `Host` header is not in `ALLOWED_HOSTS` |
| Search is slow, cyrillic substrings are not found quickly | the database `lc_ctype` must be UTF-8: `docker compose exec db psql -U sopds -c "select datname, datctype from pg_database"` and `select show_trgm('ёлка')` must not be empty. See [kubernetes.md](kubernetes.md#database) |
| fb2 to epub/kepub/azw3 fails | `docker compose logs web`; the converter timeout is `SOPDS_CONVERT_TIMEOUT` seconds; temporary files go to `SOPDS_TEMP_DIR` |
| `web` is `unhealthy` | the image health check calls `http://127.0.0.1:8001/healthz`; `docker compose logs web` |
| Port 5432 or 8001 is already in use | change `DB_HOST_PORT`, or the `ports:` mapping of `web` |

To stop everything: `docker compose down` (data stays in `pgdata`); `docker compose down -v` also deletes the
database volume.
