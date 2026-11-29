# Запуск SOPDS через Docker Compose

[English](compose.md) | **Русский**

Корневой `docker-compose.yml` поднимает PostgreSQL 18, разовую задачу `init`, сервер `web` и `scanner`.
Образ собирается из `docker/Dockerfile` (тег `sopds:local`). Подходит для одного хоста, домашнего сервера
или пробного запуска. Для кластера см. [kubernetes.ru.md](kubernetes.ru.md).

## Сервисы

| Сервис | Что делает |
|--------|------------|
| `db` | `postgres:18`, данные в именованном томе `pgdata`, порт публикуется только на `127.0.0.1:${DB_HOST_PORT:-5432}` |
| `init` | `python manage.py sopds_init`: миграции, жанры, администратор, базовые настройки; после работы завершается (`restart: "no"`) |
| `web` | gunicorn на порту 8001 (публикуется как `8001:8001`), стартует после успешного `init` |
| `scanner` | `python manage.py sopds_scanner start`, стартует после успешного `init` |

Telegram-бота в compose-файле нет, см. [Telegram-бот](#telegram-бот).

## Требования

- Docker с плагином Compose.
- Каталог с книгами. Он монтируется **только на чтение** в `/library`; контейнеры работают от uid/gid 1000,
  поэтому файлы должны читаться этим пользователем (достаточно прав на чтение для всех).

## Первый запуск

```bash
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
export LIBRARY_PATH=/path/to/your/books      # по умолчанию ./library
docker compose up -d --build
docker compose ps
```

`SECRET_KEY` обязателен (без него compose не запустится). Держите его неизменным: положите переменные в файл
`.env` рядом с `docker-compose.yml` (compose читает его сам; в git не коммитить), чтобы перезапуски и
обновления использовали то же значение.

Переменные, которые читает compose-файл:

| Переменная | По умолчанию | Смысл |
|------------|--------------|-------|
| `SECRET_KEY` | обязательна | секретный ключ Django |
| `LIBRARY_PATH` | `./library` | каталог хоста, монтируется в `/library` (только чтение) |
| `POSTGRES_PASSWORD` | `sopds` | пароль роли `sopds` (используется в `db` и как `DB_PASS`) |
| `DB_HOST_PORT` | `5432` | порт PostgreSQL на хосте (привязан к 127.0.0.1) |
| `TIME_ZONE` | `UTC` | часовой пояс, в том числе для расписания скана |
| `SOPDS_LANGUAGE` | `ru-RU` | язык интерфейса (`ru-RU` или `en-US`), применяется один раз в `sopds_init` |
| `SOPDS_INPX_ENABLE` | `True` | использовать INPX-индексы, применяется один раз в `sopds_init` |
| `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS` | `admin` / `admin@localhost` / `admin` | первый администратор |

Остальные переменные из [README](../../README.ru.md#конфигурация) (`ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
`SOPDS_SITE_URL`, `LOG_LEVEL` и др.) compose-файл не пробрасывает. Чтобы их использовать, добавьте строки в
блок `x-sopds-env` в `docker-compose.yml`.

Откройте <http://localhost:8001/> (веб) и <http://localhost:8001/opds/> (OPDS). По умолчанию включена
авторизация (`SOPDS_AUTH`): войдите под администратором, описанным ниже.

## Первый администратор

`sopds_init` создаёт пользователя из `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS`, только если
пользователя с таким именем ещё нет; существующего он не меняет. Значения по умолчанию (`admin` / `admin`)
годятся для проб. Задайте свои до первого запуска либо смените пароль потом:

```bash
docker compose exec web python manage.py changepassword admin
```

Остальных пользователей добавляйте в `http://localhost:8001/admin/`. Если порт открыт за пределы вашей сети,
поставьте перед сервисом reverse proxy с TLS и задайте `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` (см. выше).

## Сканирование библиотеки

Настройки времени выполнения хранятся в БД и меняются в `/admin/` (раздел CONSTANCE) или через `sopds_util`.
Сканер перечитывает их каждые 10 минут.

- **Расписание.** `SOPDS_SCAN_SHED_MIN`, `SOPDS_SCAN_SHED_HOUR`, `SOPDS_SCAN_SHED_DAY`, `SOPDS_SCAN_SHED_DOW`
  задаются в cron-синтаксисе. По умолчанию минута `0`, час `03`, день `10`, день недели `*`, то есть
  **раз в месяц, 10-го числа в 03:00**. Чтобы сканировать каждую ночь:

  ```bash
  docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_SHED_DAY '*'
  ```

- **Сканировать сейчас.** Установите флаг; сканер заметит его в течение 10 минут, запустит скан и сбросит флаг:

  ```bash
  docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_START_DIRECTLY True
  docker compose logs -f scanner
  ```

  Тот же флаг есть в `/admin/`: CONSTANCE, 1. General Options.
- **Разовый скан** в отдельном контейнере: `docker compose run --rm scanner python manage.py sopds_scanner scan --verbose`.
- Полезные настройки: `SOPDS_BOOK_EXTENSIONS`, `SOPDS_INPX_ENABLE` (брать метаданные из `.inpx`, не открывая
  каждый архив; аннотации при этом пустые, пока не добавить `SOPDS_INPX_FILL_ANNOTATIONS=true` в `x-sopds-env`
  или не выполнить `sopds_util fill_annotations`), `SOPDS_DELETE_LOGICAL`, `SOPDS_DOUBLES_HIDE`.
- Статистика коллекции: `docker compose exec scanner python manage.py sopds_util info`.

## Telegram-бот

Создайте бота у [@BotFather](https://t.me/botfather) и добавьте сервис в `docker-compose.yml`
(на один токен должен опрашивать только один процесс, иначе Telegram отвечает `409 Conflict`):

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

`TELEGRAM_BOT_TOKEN` положите в `.env`. Бот открыт всем пользователям Telegram (авторизации в боте нет);
отправка файлов ограничена `SOPDS_TELEBOT_FILES_PER_MIN` на чат, файлы больше 50 МБ уходят ссылкой из
`SOPDS_TELEBOT_SITE_URL` (по умолчанию из env `SOPDS_SITE_URL`).

## Обновление

```bash
git pull
docker compose build
docker compose run --rm init        # применяет новые миграции (идемпотентно)
docker compose up -d
```

Если в релизе есть миграции, сначала сделайте бэкап (см. ниже). Миграции только вперёд; для отката
восстановите дамп и соберите прежнюю ревизию.

## Бэкапы

Всё состояние лежит в PostgreSQL (библиотека доступна только на чтение и хранится на хосте). Дамп снимайте в
файл внутри контейнера и копируйте наружу: оборванный поток не даст молча испорченный бэкап.

```bash
docker compose exec db pg_dump -Fc -U sopds -f /tmp/sopds.dump sopds
docker compose exec db pg_restore --list /tmp/sopds.dump > /dev/null && echo dump-ok
docker compose cp db:/tmp/sopds.dump ./sopds-$(date +%F).dump
docker compose exec db rm /tmp/sopds.dump
```

Восстановление в пустую базу (сначала остановите писателей):

```bash
docker compose stop web scanner
docker compose cp ./sopds-2026-01-01.dump db:/tmp/sopds.dump
docker compose exec db pg_restore --no-owner --role=sopds --clean --if-exists -U sopds -d sopds /tmp/sopds.dump
docker compose exec db psql -U sopds -d sopds -c 'ANALYZE'
docker compose run --rm init
docker compose up -d
```

После каждого восстановления выполняйте `ANALYZE`, иначе у планировщика нет статистики и поиск тормозит.
Сохраняйте и `.env` (в нём `SECRET_KEY`).

## Диагностика

| Симптом | Что проверить |
|---------|---------------|
| `required variable SECRET_KEY is missing a value` | задайте `SECRET_KEY` в окружении или в `.env` |
| `init` завершается с ошибкой, `web` не стартует | `docker compose logs init` (БД недоступна, неверный `POSTGRES_PASSWORD` для существующего тома `pgdata`, ошибка миграции) |
| Неверный пароль БД после смены `POSTGRES_PASSWORD` | пароль роли задаётся только при создании тома; смените через `ALTER ROLE` или удалите том (данные пропадут) |
| После скана библиотека пуста | `docker compose exec scanner ls /library`; файлы должны читаться uid 1000; проверьте `SOPDS_ROOT_LIB` в `/admin/` (сохраняется в БД при первом `init`, compose задаёт `/library`) |
| Скан не запускается | расписание по умолчанию месячное (см. выше); используйте `SOPDS_SCAN_START_DIRECTLY` и смотрите `docker compose logs scanner` |
| Формы `/admin/` дают ошибку CSRF за прокси | задайте `CSRF_TRUSTED_ORIGINS=https://your.host` и `ALLOWED_HOSTS` в `x-sopds-env` |
| `400 Bad Request` за прокси | заголовка `Host` нет в `ALLOWED_HOSTS` |
| Поиск медленный, подстроки кириллицы ищутся долго | `lc_ctype` базы должен быть UTF-8: `docker compose exec db psql -U sopds -c "select datname, datctype from pg_database"`, а `select show_trgm('ёлка')` не должен быть пустым. См. [kubernetes.ru.md](kubernetes.ru.md#база-данных) |
| Конвертация fb2 в epub/kepub/azw3 не работает | `docker compose logs web`; таймаут конвертера `SOPDS_CONVERT_TIMEOUT` секунд; временные файлы в `SOPDS_TEMP_DIR` |
| `web` в статусе `unhealthy` | healthcheck образа обращается к `http://127.0.0.1:8001/healthz`; `docker compose logs web` |
| Порт 5432 или 8001 занят | измените `DB_HOST_PORT` или `ports:` у `web` |

Остановка: `docker compose down` (данные остаются в `pgdata`); `docker compose down -v` удалит и том с БД.
