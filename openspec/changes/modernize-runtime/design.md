## Context

Мотивация — proposal.md. Текущие ограничения:
- `sopds/settings.py` читает `DB_*`/`TIME_ZONE` через `os.environ[...]` (KeyError при отсутствии), `SECRET_KEY` — из файла `/sopds/secret.key` с закоммиченным фолбэком, `DEBUG=True`, `ALLOWED_HOSTS=['*']`, нет `STATIC_ROOT`/`LOGGING`.
- Пути (temp, конвертеры, nocover, root lib) хранятся в constance-БД и указывают внутрь `/sopds`.
- Межпроцессное взаимодействие web↔scanner только через БД (`SOPDS_SCAN_START_DIRECTLY`, ключи расписания) — разнесение по подам безопасно.
- `sopds_scanner.scan()` выполняет весь скан в одной `transaction.atomic()` без `try/finally` для флага активности.

## Goals / Non-Goals

**Goals:** приложение стартует на Python 3.13/Django 5.2; каждый процесс — отдельная foreground-команда, пригодная для пода; конфигурация полностью из env; воспроизводимый образ из этого репо.

**Non-Goals:** оптимизация запросов/сканера (кроме устойчивости), смена схемы БД.

## Decisions

- **Ступенчатый апгрейд Django** 2.1→2.2→3.2→4.2→5.2 в одной ветке, на каждой ступени зелёные тесты. Альтернатива «сразу 5.2» — отклонена: сложнее локализовать поломки.
- **Тесты на PostgreSQL**, не SQLite: код использует `StringAgg`, raw SQL и `pg_optimize`. В CI — service-контейнер `postgres:18`.
- **Конфигурация:** простой модуль `sopds/env.py` (обёртки `env_str/env_bool/env_list`) без новых зависимостей. Альтернатива django-environ — лишняя зависимость ради 10 переменных.
- **Статика:** whitenoise + `collectstatic` при сборке образа. Альтернатива nginx-sidecar (upstream ветка `nginx`) — лишний контейнер.
- **Web-сервер:** gunicorn `gthread` (workers=2, threads=4, timeout=120 — конвертация fb2 синхронна).
- **zipf → stdlib:** `zipfile.ZipFile(path, metadata_encoding=config.SOPDS_ZIPCODEPAGE)` (Python ≥3.11) для чтения; запись — обычный `zipfile`. Альтернатива — оставить форк и чинить `imp`: тащит 1770 строк устаревшего кода.
- **constance:** pip `django-constance` 4.x, backend `constance.backends.database.DatabaseBackend`; его миграции `0002_migrate_from_old_table`, `0003_drop_pickle` переносят данные. Таблица старого app `database` удаляется миграцией пакета.
- **`sopds_init`** (management command): `migrate` → `loaddata genre` если жанров нет → суперюзер из `SOPDS_SU_*`, если нет пользователя → `setconf` только для отсутствующих ключей (`SOPDS_ROOT_LIB`, `SOPDS_LANGUAGE`, `SOPDS_INPX_ENABLE`, конвертеры). Никаких деструктивных операций.
- **Сканер:** `try/finally` сбрасывает флаг активности; `close_old_connections()` вместо `del connections._connections.default`; лог — stdout.
- **Образ:** `python:3.13-slim`, multi-stage (uv sync → runtime), пользователь `sopds` (uid 1000), `WORKDIR /sopds`; fb2c закреплённой версии, ассет по `TARGETARCH`, проверка sha256; `ENTRYPOINT` отсутствует — команда задаётся подом.
- **Health:** `/healthz` — 200 без обращения к БД; `/readyz` — `SELECT 1`, 503 при ошибке; оба вне `BasicAuthMiddleware` и локалей.

## Risks / Trade-offs

- [constance-миграция pickle→JSON не распознает значения] → проверка на копии прод-дампа (`pg_dump` из embedded PG) в локальном compose до переезда.
- [Тесты завязаны на русские названия языков форка (`sopdscan.py:35-42`)] → фиксируем текущее поведение форка как ожидаемое.
- [fb2c на arm64 никогда не проверялся] → smoke-конвертация в CI для обеих архитектур через QEMU.

## Migration Plan

Код выкатывается только вместе с переездом (`helm-deploy-split-components`); до этого прод работает на старом образе. Откат — старый релиз и embedded PG.
