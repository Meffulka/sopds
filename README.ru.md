# SOPDS

[English](README.md) | **Русский**

SOPDS (Simple OPDS) — self-hosted каталог электронных книг. Сканер обходит каталог с файлами книг,
складывает метаданные в PostgreSQL и отдаёт коллекцию через:

- **OPDS** (`/opds/`) для приложений-читалок (KOReader, FBReader, Moon+ Reader и др.);
- **веб-интерфейс** (`/web/`, корень сайта перенаправляет туда): поиск, обложки, аннотации, онлайн-читалка;
- **Telegram-бота**: поиск и получение книг в чате;
- админку (`/admin/`) с настройками времени выполнения (django-constance).

Репозиторий — форк [mitshel/sopds](https://github.com/mitshel/sopds) через
[ichbinkirgiz/sopds](https://github.com/ichbinkirgiz/sopds), доработанный под контейнеры: Django 5.2,
Python 3.13, только PostgreSQL, настройка через переменные окружения, образ контейнера и Helm-чарт.

## Скриншоты

Веб-интерфейс рендерится на сервере (шаблоны Django, [Pico CSS](https://picocss.com), [htmx](https://htmx.org)):
поиск по мере ввода, светлая и тёмная тема по системной настройке, нижние вкладки на телефоне.
На скриншотах — маленькая тестовая библиотека из `opds_catalog/tests/data`.

| Поиск (десктоп, светлая тема) | Карточка книги (десктоп, тёмная тема) |
|---|---|
| ![Результаты поиска, десктоп, светлая тема](docs/screenshots/desktop-light-search.png) | ![Карточка книги, десктоп, тёмная тема](docs/screenshots/desktop-dark-book.png) |

| Поиск (телефон) | Карточка книги (телефон, тёмная) | Авторы (телефон) |
|---|---|---|
| <img src="docs/screenshots/mobile-light-search.png" alt="Результаты поиска на телефоне" width="260"> | <img src="docs/screenshots/mobile-dark-book.png" alt="Карточка книги на телефоне, тёмная тема" width="260"> | <img src="docs/screenshots/mobile-light-authors.png" alt="Авторы по алфавиту на телефоне" width="260"> |

## Возможности

- Сканирование обычных каталогов, ZIP-архивов и **INPX**-индексов (коллекции в стиле Флибусты/Librusec);
  расширения настраиваются (по умолчанию `.pdf .djvu .fb2 .epub .mobi`).
- Поиск **нечувствителен к е/ё** (`елка` находит `ёлка`) и ищет подстроки через GIN-индексы `pg_trgm`.
- **Конвертация fb2 в epub / kepub / azw3 на лету** через [fb2cng](https://github.com/rupor-github/fb2cng)
  (`fbc`, GPL-3.0), он уже входит в образ. Старый адрес `/opds/convert/<id>/mobi/` теперь отдаёт azw3.
- Обложки, аннотации, жанры, серии, авторы, скрытие дубликатов, алфавитное меню.
- Авторизация (`SOPDS_AUTH`): веб-сессия или HTTP Basic для OPDS, пользователи в `/admin/`.
- Telegram-бот (long polling) с лимитом отправки файлов на чат.
- Эндпоинты для оркестратора: `GET /healthz` (liveness), `GET /readyz` (readiness, проверяет БД).
- Логи пишутся в stdout/stderr; секреты вычищаются из записей лога.

## Архитектура

Один образ, несколько процессов, у каждого своя команда запуска:

| Компонент | Команда | Примечания |
|-----------|---------|------------|
| web | `gunicorn sopds.wsgi:application` (CMD образа, порт 8001) | без состояния, реплик может быть несколько; статика через whitenoise |
| scanner | `python manage.py sopds_scanner start` | планировщик в foreground; **ровно один** экземпляр |
| telebot | `python manage.py sopds_telebot start` | long polling; **ровно один** экземпляр на токен; опционально |
| init | `python manage.py sopds_init` | идемпотентная разовая задача: миграции, жанры, администратор, базовые настройки |

Все компоненты работают с одной базой **PostgreSQL** (16 и новее; в compose используется 18) с расширением
`pg_trgm` (создаётся миграцией). Библиотека книг монтируется в `/library` только на чтение. Образ работает
от uid/gid 1000. PostgreSQL в образ **не** входит (Helm-чарт может поднять встроенный).

Настройки времени выполнения (расписание скана, язык, авторизация, лимиты и т. п.) хранятся в БД и
меняются в `/admin/` (Constance) или командой `python manage.py sopds_util setconf KEY VALUE`.
Параметры развёртывания (БД, секреты, пути конвертеров) задаются переменными окружения.

## Быстрый старт (Docker Compose)

```bash
git clone https://github.com/Meffulka/sopds.git && cd sopds
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
export LIBRARY_PATH=/path/to/your/books     # монтируется в /library только на чтение
docker compose up -d --build                # db -> init (разово) -> web + scanner
```

Откройте <http://localhost:8001/>. Администратор по умолчанию — `admin` / `admin` (dev-значения: задайте
`SOPDS_SU_*` до первого запуска или смените пароль после). Первый скан пройдёт по расписанию; чтобы запустить
его сразу:

```bash
docker compose exec scanner python manage.py sopds_util setconf SOPDS_SCAN_START_DIRECTLY True
```

Подробности, бэкапы и диагностика: [docs/deploy/compose.ru.md](docs/deploy/compose.ru.md).

## Конфигурация

Переменные окружения (см. `sopds/settings.py`, `sopds/env.py`). Булевы значения: `1/true/yes/on` и `0/false/no/off`.

| Переменная | По умолчанию | Назначение |
|------------|--------------|------------|
| `SECRET_KEY` | обязательна | секретный ключ Django; без него процесс не стартует; одинаков у всех реплик |
| `DEBUG` | `false` | режим отладки, в production не включать |
| `ALLOWED_HOSTS` | `*` | имена хостов через запятую |
| `CSRF_TRUSTED_ORIGINS` | пусто | origin'ы через запятую, например `https://sopds.example.com` |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` | `localhost` / `5432` / `sopds` / `sopds` | подключение к PostgreSQL |
| `DB_PASS` | пусто | пароль PostgreSQL |
| `TIME_ZONE` | `UTC` | часовой пояс (в т. ч. для расписания скана) |
| `LOG_LEVEL` | `INFO` | корневой уровень логирования |
| `STATIC_ROOT` | `<app>/staticfiles` | куда пишет `collectstatic` (в образе собрано при сборке) |
| `WHITENOISE_USE_FINDERS` | значение `DEBUG` | отдавать статику без `collectstatic` |
| `SOPDS_SU_NAME` / `SOPDS_SU_EMAIL` / `SOPDS_SU_PASS` | нет | для `sopds_init`: администратор создаётся, только если такого пользователя нет (нужны имя и пароль) |
| `SOPDS_ROOT_LIB` | `books/` | путь к библиотеке; `sopds_init` сохраняет его, только если настройка ещё не задавалась |
| `SOPDS_LANGUAGE` | `en-US` | язык интерфейса (`ru-RU` или `en-US`); то же правило «только при init» |
| `SOPDS_INPX_ENABLE` | `false` | использовать INPX-индексы; то же правило (в compose задано `True`) |
| `SOPDS_FB2_CONVERTER` | пусто (в образе: `/sopds/convert/fbc/fbc`) | бинарник `fbc`, путь от корня приложения или абсолютный; пусто — конвертация не предлагается |
| `SOPDS_FB2_CONVERTER_CONFIG` | пусто (в образе: `/sopds/convert/fbc/fbc.yaml`) | необязательный YAML-конфиг `fbc` (качество картинок, размер экрана; см. `fbc dumpconfig`) |
| `SOPDS_TEMP_DIR` | `$TMPDIR/sopds` | временный каталог конвертеров |
| `SOPDS_CONVERT_TIMEOUT` | `120` | начальный таймаут конвертера, секунды |
| `SOPDS_INPX_FILL_ANNOTATIONS` | `false` | извлекать аннотации INPX при скане (медленно); иначе `sopds_util fill_annotations` |
| `TELEGRAM_BOT_TOKEN` | пусто | токен бота; приоритетнее `SOPDS_TELEBOT_API_TOKEN` из админки; без токена бот завершается с кодом 1 |
| `SOPDS_SITE_URL` | пусто | публичный адрес сайта, значение по умолчанию для `SOPDS_TELEBOT_SITE_URL` (ссылки на файлы > 50 МБ) |

Полезные команды: `sopds_util info | getconf | setconf KEY VALUE | fill_annotations | renormalize | pg_optimize`,
`sopds_scanner scan` (разовый скан), `changepassword <user>`. `sopds_util clear` стирает весь каталог.

## Руководства по развёртыванию

- Docker Compose: [docs/deploy/compose.ru.md](docs/deploy/compose.ru.md)
- Kubernetes (Helm-чарт `deploy/helm/sopds`): [docs/deploy/kubernetes.ru.md](docs/deploy/kubernetes.ru.md).
  Нет PostgreSQL? `postgresql.enabled=true` поднимет встроенную однорепличную БД; либо существующая /
  управляемая БД, либо CloudNativePG ([варианты БД](docs/deploy/kubernetes.ru.md#база-данных)).
- Миграция со старого однопода: [docs/runbooks/cutover.md](docs/runbooks/cutover.md)
- Детали образа: [docker/README.md](docker/README.md)

## Разработка

Нужны: Python 3.13, [uv](https://docs.astral.sh/uv/), Docker (для тестовой БД).

```bash
uv sync                                                       # зависимости из uv.lock
docker compose -f docker-compose.test.yml up -d postgres      # PostgreSQL 18 на 127.0.0.1:55432
uv run pytest                                                 # параметры БД по умолчанию указывают на этот контейнер
uv run ruff check .
```

Порт тестовой БД меняется через `SOPDS_TEST_PG_PORT` (тогда задайте и соответствующий `DB_PORT`).
Проектные изменения ведутся как предложения [OpenSpec](https://github.com/Fission-AI/OpenSpec) в `openspec/`
(`openspec validate --all --strict`). Проверки чарта: `deploy/helm/check.sh` (нужны helm, kubeconform, helm-unittest).

## Авторы и лицензия

- Оригинальный проект: **Simple OPDS**, Дмитрий Шелепнёв (mitshel), <https://github.com/mitshel/sopds>, <http://www.sopds.ru>.
- Форк с тёмной темой, расширенной карточкой книги, онлайн-читалкой и русским интерфейсом: [@ichbinkirgiz](https://github.com/ichbinkirgiz/sopds);
  тёмная тема взята у [@iAHTOH](https://github.com/iAHTOH). Вариант Docker-сборки с nginx сделал
  [@deathmond1987](https://github.com/deathmond1987).
- Этот форк: образ контейнера, Helm-чарт, работа только с PostgreSQL, переписанные поиск и Telegram-бот.

Лицензия: GNU General Public License v3 или новее, см. [License](License) (текст на русском, оригинальное
авторское право (C) 2017 Дмитрий Шелепнёв).
