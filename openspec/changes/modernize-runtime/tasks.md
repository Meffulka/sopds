## 1. Тестовый каркас (до любых изменений поведения)

- [x] 1.1 `pyproject.toml` (пока Django 2.2/py3.10-совместимый набор) + pytest-django + `conftest.py` с PostgreSQL из env; `docker-compose.test.yml` с postgres
- [x] 1.2 Откатить форковый `dateTime` в `opds_catalog/models.py` на `default=timezone.now` / `timezone.now()` (совпадает с `0001`); тест на `addbook` и `update_known_counters`
- [x] 1.3 Починить существующие тесты (`assertEquals`, ожидания языка в `tests/test_scan.py:37,76`, setUp `test_models.py:31`)
- [x] 1.4 Характеризационные тесты: OPDS-фиды (корень, поиск m/b/e, авторы, серии, жанры), web-поиск, сканер на `tests/data` (fb2/zip/inpx), скачивание/zip через тестовый клиент
- [x] 1.5 Удалить `opds_catalog/fb2parse.py`, `dl.Cover0`, `tests/test_parsers.py` (покрывает только legacy-парсер)

## 2. Апгрейд Python/Django

- [x] 2.1 Удалить форк `opds_catalog/zipf.py`, перейти на stdlib `zipfile` (`metadata_encoding=config.SOPDS_ZIPCODEPAGE` для чтения); тест на cp866-имена в zip
- [x] 2.2 Django 2.2 → 3.2: `postgresql` ENGINE, `{% load static %}`, `django.utils.six`, `DEFAULT_AUTO_FIELD`; тесты зелёные
- [x] 2.3 Вендоренный `constance/` → pip `django-constance`; тест чтения/записи ключей; прогон миграций на копии прод-дампа (прогон на прод-дампе не выполнен — дамп недоступен агенту; покрыто тестом миграции `constance_config`)
- [x] 2.4 Django 3.2 → 4.2: `gettext*`, `path/re_path`, escape-последовательности (sopdscan.py:258, views.py:40, book_tools), `Image.ANTIALIAS`; тесты зелёные
- [x] 2.5 Django 4.2 → 5.2 + Python 3.13 + psycopg 3: `USE_L10N`, logout по POST в `templates/admin/base.html`, `codecs.open`, `tempfile.mktemp`; тесты зелёные
- [x] 2.6 ruff (конфиг в `pyproject.toml`), исправить находки уровня ошибок

## 3. Конфигурация и процессы

- [ ] 3.1 Тесты на `sopds/env.py` и settings (обязательный `SECRET_KEY`, дефолты, `DEBUG=False`)
- [ ] 3.2 `sopds/env.py` + перевод settings на env; `LOGGING` в stdout; `STATIC_ROOT` + whitenoise; удалить `CACHE_BACKEND`, `UpdateCacheMiddleware`
- [ ] 3.3 Тесты `/healthz` и `/readyz` (в т.ч. при `SOPDS_AUTH` и недоступной БД); реализация, исключение из `BasicAuthMiddleware`
- [ ] 3.4 Тест: сканер после исключения выполняет следующий скан; `try/finally` + `close_old_connections()` в `sopds_scanner`
- [ ] 3.5 Команды `sopds_scanner start` и `sopds_telebot start` — foreground без pid/daemon; удалить `sopds_server` (заменён gunicorn)
- [ ] 3.6 Тесты `sopds_init` (пустая БД; повторный запуск на заполненной БД не меняет данные); реализация

## 4. Образ и CI

- [ ] 4.1 `docker/Dockerfile`: multi-stage, python:3.13-slim, uv, non-root, `collectstatic`, fb2c закреплённой версии по `TARGETARCH` + sha256, libpq/tzdata
- [ ] 4.2 Удалить `docker/scripts/{start.sh,superuser.exp}`, `docker/.github`, `requirements.txt`; обновить `docker/README.md`
- [ ] 4.3 `.github/workflows/ci.yml`: ruff → pytest (postgres:18 service, coverage) → buildx amd64+arm64 → push `ghcr.io/meffulka/sopds:sha-<short>` (+ semver на тег)
- [ ] 4.4 `docker-compose.yml` для локального запуска (postgres + web + scanner)

## 5. Проверка

- [ ] 5.1 `pytest` зелёный, покрытие изменённого кода ≥80%, `ruff check` чистый
- [ ] 5.2 Локально в compose на копии прод-дампа: миграции проходят, constance-ключи читаются, web/OPDS открываются, поиск и скачивание работают, сканер по `SOPDS_SCAN_START_DIRECTLY`
- [ ] 5.3 Конвертация fb2→epub в образе amd64 и arm64
- [ ] 5.4 `openspec validate modernize-runtime --strict`
