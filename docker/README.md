# SOPDS container image

Образ: `ghcr.io/meffulka/sopds` (linux/amd64, linux/arm64). Теги: `sha-<short>` на каждый коммит
в `master`, `X.Y.Z` / `X.Y` на git-тег `vX.Y.Z`.

Образ содержит только приложение (Python 3.13, gunicorn, whitenoise, fbc из fb2cng).
PostgreSQL внутри образа **нет** — нужна внешняя БД (в compose/Helm — отдельный сервис).
Каждый процесс — отдельный контейнер с одним и тем же образом, команда задаётся при запуске
(`ENTRYPOINT` не задан):

| Компонент | Команда |
|-----------|---------|
| web (по умолчанию, порт 8001) | `gunicorn sopds.wsgi:application ...` (CMD образа) |
| сканер библиотеки | `python manage.py sopds_scanner start` |
| Telegram-бот | `python manage.py sopds_telebot start` |
| инициализация БД (идемпотентно) | `python manage.py sopds_init` |

Образ запускается от пользователя `sopds` (uid/gid 1000); библиотека монтируется в `/library` (read-only).

## Переменные окружения

| Переменная | Обязательна | Назначение |
|------------|-------------|------------|
| `SECRET_KEY` | да | ключ Django; без него процесс не стартует. Должен быть одинаковым у всех реплик |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS` | да (хост/имя/пользователь/пароль) | подключение к PostgreSQL (`DB_PORT` по умолчанию 5432) |
| `TIME_ZONE` | нет | часовой пояс, по умолчанию `UTC` |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | нет | списки через запятую |
| `DEBUG` | нет | `true` только для отладки; по умолчанию выключен |
| `SOPDS_SU_NAME`, `SOPDS_SU_EMAIL`, `SOPDS_SU_PASS` | для `sopds_init` | администратор создаётся, только если его ещё нет |
| `SOPDS_ROOT_LIB`, `SOPDS_LANGUAGE`, `SOPDS_INPX_ENABLE` | для `sopds_init` | базовые настройки; применяются только если ключ ещё не задан |
| `SOPDS_FB2_CONVERTER` | нет (в образе: `/sopds/convert/fbc/fbc`) | бинарник `fbc` (путь относительно корня приложения или абсолютный); только env, пусто — конвертация (epub/kepub/azw3) не предлагается |
| `SOPDS_FB2_CONVERTER_CONFIG` | нет (в образе: `/sopds/convert/fbc/fbc.yaml`) | YAML-конфиг `fbc` (исходник — `docker/fbc/fbc.yaml`); свой можно смонтировать и указать здесь |
| `SOPDS_TEMP_DIR` | нет (по умолчанию `$TMPDIR/sopds`) | временный каталог конвертеров; только env |
| `SOPDS_COVER_CACHE_DIR` | нет (по умолчанию `<SOPDS_TEMP_DIR>/covers`) | дисковый кэш обложек/миниатюр, общий для воркеров; эфемерный, можно удалять |
| `SOPDS_CACHE_TIMEOUT`, `SOPDS_CACHE_MAX_ENTRIES` | нет (`600`, `2000`) | in-process кэш Django (LocMem): TTL в секундах и лимит записей на воркер |
| `TELEGRAM_BOT_TOKEN` | для бота | токен бота; приоритетнее `SOPDS_TELEBOT_API_TOKEN` из админки; без токена бот завершается с кодом 1 |
| `SOPDS_SITE_URL` | нет | публичный адрес сайта (`https://...`), значение по умолчанию для `SOPDS_TELEBOT_SITE_URL` — ссылки на файлы > 50 МБ |
| `SOPDS_INPX_FILL_ANNOTATIONS` | нет (по умолчанию `false`) | извлекать аннотации INPX-книг при скане (иначе `sopds_util fill_annotations`) |

Логи пишутся в stdout/stderr. Статика собирается при сборке образа и отдаётся через whitenoise.

## Локальный запуск

Подробное руководство: [docs/deploy/compose.ru.md](../docs/deploy/compose.ru.md)
(Kubernetes: [docs/deploy/kubernetes.ru.md](../docs/deploy/kubernetes.ru.md)).

Из корня репозитория:

```bash
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
export LIBRARY_PATH=/path/to/library
docker compose up -d --build         # db -> init (sopds_init, one-shot) -> web + scanner
open http://localhost:8001/
```

Миграция существующей базы: восстановить дамп в сервис `db`
(`docker compose exec -T db psql -U sopds sopds < dump.sql`), затем `docker compose run --rm init` (применит недостающие миграции).
Порт БД на хосте задаётся `DB_HOST_PORT` (по умолчанию 5432).

## Сборка вручную

```bash
docker buildx build -f docker/Dockerfile -t sopds:dev .
```

Образ собирается по `pyproject.toml` + `uv.lock` (`uv sync --frozen`). `fbc`
([fb2cng](https://github.com/rupor-github/fb2cng), преемник архивного fb2converter) скачивается
по закреплённой версии (`FBC_VERSION`) и проверяется по sha256 для каждой архитектуры; при обновлении
версии нужно обновить `FBC_SHA256_AMD64` / `FBC_SHA256_ARM64` в `docker/Dockerfile`. Старые переменные
`SOPDS_FB2TOEPUB` / `SOPDS_FB2TOMOBI` (обёртки fb2c с другим CLI) больше не читаются.

> Раньше образ запускал встроенный PostgreSQL через `start.sh` и пересоздавал каталог при первом запуске
> (`sopds_util clear`). Этого больше нет: инициализация — `sopds_init`, данные никогда не удаляются.
