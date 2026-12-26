# SOPDS

**English** | [Русский](README.ru.md)

SOPDS (Simple OPDS) is a self-hosted catalog of electronic books. It scans a directory of book
files, stores the metadata in PostgreSQL and serves the collection over:

- **OPDS** (`/opds/`) for e-reader apps (KOReader, FBReader, Moon+ Reader, ...);
- a **web UI** (`/web/`, the site root redirects there) with search, covers, annotations and an online reader;
- a **Telegram bot** for searching and receiving books in a chat;
- an admin site (`/admin/`) with the runtime settings (django-constance).

This repository is a fork of [mitshel/sopds](https://github.com/mitshel/sopds) via
[ichbinkirgiz/sopds](https://github.com/ichbinkirgiz/sopds), modernised for containers: Django 5.2,
Python 3.13, PostgreSQL only, configuration through environment variables, a container image and a Helm chart.

## Screenshots

The web UI is server-rendered (Django templates, [Pico CSS](https://picocss.com), [htmx](https://htmx.org)):
live search, light and dark themes following the system setting, a bottom tab bar on phones.
Screenshots use the small test library from `opds_catalog/tests/data`.

| Search (desktop, light) | Book page (desktop, dark) |
|---|---|
| ![Search results, desktop, light theme](docs/screenshots/desktop-light-search.png) | ![Book page, desktop, dark theme](docs/screenshots/desktop-dark-book.png) |

| Search (phone) | Book page (phone, dark) | Authors (phone) |
|---|---|---|
| <img src="docs/screenshots/mobile-light-search.png" alt="Search results on a phone" width="260"> | <img src="docs/screenshots/mobile-dark-book.png" alt="Book page on a phone, dark theme" width="260"> | <img src="docs/screenshots/mobile-light-authors.png" alt="Authors alphabet on a phone" width="260"> |

## Features

- Scans plain directories, ZIP archives and **INPX** indexes (Flibusta/Librusec style collections);
  supported extensions are configurable (`.pdf .djvu .fb2 .epub .mobi` by default).
- Search is **e/yo-insensitive** (`елка` finds `ёлка`) and matches substrings through `pg_trgm` GIN indexes.
- **fb2 to epub / kepub / azw3 conversion on the fly** with [fb2cng](https://github.com/rupor-github/fb2cng)
  (`fbc`, GPL-3.0), bundled into the image. The legacy `/opds/convert/<id>/mobi/` URL now serves azw3.
- Covers, annotations, genres, series, authors, duplicate hiding, alphabet menus.
- Authentication (`SOPDS_AUTH`): web session or OPDS HTTP Basic, users managed in `/admin/`.
- Telegram bot (long polling) with a per-chat rate limit for file delivery.
- Health endpoints for orchestrators: `GET /healthz` (liveness), `GET /readyz` (readiness, checks the database).
- Logs go to stdout/stderr; secrets are redacted from log records.

## Architecture

One container image, several processes, each started with its own command:

| Component | Command | Notes |
|-----------|---------|-------|
| web | `gunicorn sopds.wsgi:application` (image default, port 8001) | stateless, may have several replicas; static files via whitenoise |
| scanner | `python manage.py sopds_scanner start` | foreground cron scheduler; **exactly one** instance |
| telebot | `python manage.py sopds_telebot start` | long polling; **exactly one** instance per token; optional |
| init | `python manage.py sopds_init` | idempotent one-shot: migrations, genres, admin user, base settings |

All components share one **PostgreSQL** database (16 or newer; the compose file uses 18) with the `pg_trgm`
extension (created by a migration). The book library is mounted read-only at `/library`. The image runs as
uid/gid 1000. PostgreSQL is **not** part of the image (the Helm chart can optionally bundle one).

Runtime settings (scan schedule, language, auth, limits, ...) live in the database and are edited in
`/admin/` (Constance) or with `python manage.py sopds_util setconf KEY VALUE`. Deployment settings
(database, secrets, converter paths) come from environment variables.

## Quick start (Docker Compose)

```bash
git clone https://github.com/Meffulka/sopds.git && cd sopds
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
export LIBRARY_PATH=/path/to/your/books     # mounted read-only at /library
docker compose up -d --build                # db -> init (one-shot) -> web + scanner
```

Open <http://localhost:8001/>. The default administrator is `admin` / `admin` (dev defaults, set
`SOPDS_SU_*` before the first start or change the password afterwards). The first scan runs on the schedule;
to start it right away:

```bash
docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_START_DIRECTLY True
```

Details, backups and troubleshooting: [docs/deploy/compose.md](docs/deploy/compose.md).

## Configuration

Environment variables (see `sopds/settings.py`, `sopds/env.py`). Booleans accept `1/true/yes/on` and `0/false/no/off`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `SECRET_KEY` | required | Django secret key; the process does not start without it; identical for all replicas |
| `DEBUG` | `false` | debug mode, never in production |
| `ALLOWED_HOSTS` | `*` | comma-separated host names |
| `CSRF_TRUSTED_ORIGINS` | empty | comma-separated origins, e.g. `https://sopds.example.com` |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` | `localhost` / `5432` / `sopds` / `sopds` | PostgreSQL connection |
| `DB_PASS` | empty | PostgreSQL password |
| `TIME_ZONE` | `UTC` | time zone (also for the scan schedule) |
| `LOG_LEVEL` | `INFO` | root log level |
| `STATIC_ROOT` | `<app>/staticfiles` | where `collectstatic` writes (built into the image) |
| `WHITENOISE_USE_FINDERS` | value of `DEBUG` | serve static files without `collectstatic` |
| `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS` | none | used by `sopds_init`: the admin is created only if the user does not exist (needs name and password) |
| `SOPDS_ROOT_LIB` | `books/` | library path; `sopds_init` stores it only if the setting was never saved |
| `SOPDS_LANGUAGE` | `en-US` | UI language (`ru-RU` or `en-US`); same init-only rule |
| `SOPDS_INPX_ENABLE` | `false` | use INPX indexes; same init-only rule (the compose file sets `True`) |
| `SOPDS_FB2_CONVERTER` | empty (image: `/sopds/convert/fbc/fbc`) | `fbc` binary, path relative to the app root or absolute; empty disables conversions |
| `SOPDS_FB2_CONVERTER_CONFIG` | empty (image: `/sopds/convert/fbc/fbc.yaml`) | optional `fbc` YAML config (image quality, screen size; see `fbc dumpconfig`) |
| `SOPDS_TEMP_DIR` | `$TMPDIR/sopds` | scratch directory for converters |
| `SOPDS_CONVERT_TIMEOUT` | `120` | initial converter timeout, seconds |
| `SOPDS_INPX_FILL_ANNOTATIONS` | `false` | extract INPX annotations during the scan (slow); otherwise run `sopds_util fill_annotations` |
| `TELEGRAM_BOT_TOKEN` | empty | bot token; wins over `SOPDS_TELEBOT_API_TOKEN` from the admin; without a token the bot exits with code 1 |
| `SOPDS_SITE_URL` | empty | public site URL, default of `SOPDS_TELEBOT_SITE_URL` (download links for files over 50 MB) |

Useful management commands: `sopds_util info | getconf | setconf KEY VALUE | fill_annotations | renormalize | pg_optimize`,
`sopds_scanner scan` (one-off scan), `changepassword <user>`. `sopds_util clear` wipes the whole catalog.

## Deployment guides

- Docker Compose: [docs/deploy/compose.md](docs/deploy/compose.md)
- Kubernetes (Helm chart `deploy/helm/sopds`): [docs/deploy/kubernetes.md](docs/deploy/kubernetes.md).
  No PostgreSQL yet? Set `postgresql.enabled=true` for a bundled single-replica database; or use an existing /
  managed one, or CloudNativePG ([Database options](docs/deploy/kubernetes.md#database)).
- Migration from the legacy single-pod chart: [docs/runbooks/cutover.md](docs/runbooks/cutover.md)
- Container image details: [docker/README.md](docker/README.md)

## Development

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Docker (for the test database).

```bash
uv sync                                                       # dependencies from uv.lock
docker compose -f docker-compose.test.yml up -d postgres      # PostgreSQL 18 on 127.0.0.1:55432
uv run pytest                                                 # DB settings default to that container
uv run ruff check .
```

The test database port can be changed with `SOPDS_TEST_PG_PORT` (then pass matching `DB_PORT`).
Design changes are tracked as [OpenSpec](https://github.com/Fission-AI/OpenSpec) proposals in `openspec/`
(`openspec validate --all --strict`). Chart checks: `deploy/helm/check.sh` (needs helm, kubeconform, helm-unittest).

## Credits and license

- Original project: **Simple OPDS** by Dmitry Shelepnev (mitshel), <https://github.com/mitshel/sopds>, <http://www.sopds.ru>.
- Fork with the dark theme, book details, online reader and Russian UI: [@ichbinkirgiz](https://github.com/ichbinkirgiz/sopds);
  the dark theme comes from [@iAHTOH](https://github.com/iAHTOH). A nginx variant of the Docker setup was done by
  [@deathmond1987](https://github.com/deathmond1987).
- This fork: container image, Helm chart, PostgreSQL-only runtime, search and Telegram bot rewrite.

Licensed under the GNU General Public License v3 or later; see [License](License) (text in Russian, original
copyright (C) 2017 Dmitry Shelepnev).
