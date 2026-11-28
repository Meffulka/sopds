## Why

Весь стек EOL (Python 3.10, Django 2.1, PTB 13.5, Alpine 3.16), приложение не стартует на Python ≥3.12 (`opds_catalog/zipf.py:9` — `import imp`), а запускается только как «всё в одном контейнере» с `runserver` и `DEBUG=True`. Без модернизации невозможны ни Helm-деплой по компонентам, ни новый бот, ни безопасная эксплуатация.

## What Changes

- Тестовый каркас: pytest-django против PostgreSQL; починка существующих тестов; характеризационные тесты OPDS/web/сканера/скачивания **до** апгрейда.
- Откат форковой правки дат в `opds_catalog/models.py:38-39,48,108,113,141` (строка `dateTime`, вычисленная при импорте) → `timezone.now`.
- Python 3.13, Django 5.2 LTS (ступенями 2.2→3.2→4.2→5.2), psycopg 3, `pyproject.toml` + lock (uv); снятие всех deprecated API.
- **BREAKING (внутреннее)**: удаление форка `opds_catalog/zipf.py` → stdlib `zipfile` с `metadata_encoding` из `SOPDS_ZIPCODEPAGE`.
- **BREAKING (внутреннее)**: вендоренный `constance/` → pip `django-constance` 4.x c миграцией данных `constance_config`.
- Конфигурация через переменные окружения; `DEBUG=False`; `SECRET_KEY` обязателен; логи в stdout; статика через whitenoise.
- Процессы: gunicorn для web; сканер и бот — foreground без pid/daemon; сканер не «залипает» после исключения.
- Эндпоинты `/healthz` и `/readyz`.
- Идемпотентная команда `sopds_init` вместо `docker/scripts/start.sh` (без `sopds_util clear`).
- Новый `docker/Dockerfile` (python:3.13-slim, non-root, закреплённый fb2c под amd64/arm64) и CI в `.github/workflows` (lint, tests, multi-arch build → GHCR).
- Удаление мёртвого кода: `opds_catalog/fb2parse.py`, `dl.Cover0`, `docker/.github`, `docker/scripts/{start.sh,superuser.exp}`.

## Capabilities

### New Capabilities
- `runtime-configuration`: как приложение получает конфигурацию и секреты из окружения, безопасные значения по умолчанию, логирование.
- `health-endpoints`: liveness/readiness эндпоинты для оркестратора.
- `catalog-bootstrap`: идемпотентная инициализация БД и каталога без потери данных.
- `library-scanner`: поведение сканера библиотеки как долгоживущего процесса (расписание, ручной запуск, устойчивость к ошибкам).

### Modified Capabilities
<!-- нет существующих спецификаций -->

## Impact

- Код: `sopds/settings.py`, `sopds/urls.py`, `opds_catalog/{urls,models,feeds,dl,sopdscan,opdsdb}.py`, `sopds_web_backend/{urls,views}.py`, шаблоны (`{% load staticfiles %}`), `opds_catalog/management/commands/*`, удаление `constance/` и `zipf.py`.
- Зависимости: Django 5.2, psycopg 3, django-constance 4.x, gunicorn, whitenoise, pytest-django, ruff; удаление `requirements.txt` в пользу `pyproject.toml`.
- Сборка/доставка: `docker/Dockerfile`, `.github/workflows/ci.yml`, образ `ghcr.io/meffulka/sopds`.
- Данные: миграции Django + constance (pickle→JSON) выполняются на существующей БД при переезде (change `helm-deploy-split-components`).

## Non-goals

- Изменение поиска (change `fix-search-yo-normalization`), бота (`rewrite-telegram-bot`), файлового сервиса (`book-files-service`), производительности (`refactor-optimize-core`).
- Смена app root `/sopds` в образе (пути хранятся в constance).

## Risks / rollback

- Миграция constance с pickle на JSON может не принять отдельные значения → прогон на копии прод-дампа до переезда; откат — старый образ + старая БД (embedded PG не трогается до переезда).
- Прыжок Django через 4 мажора → ступенчатый апгрейд под зелёными тестами.
