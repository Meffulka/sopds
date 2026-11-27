## Context

Спецификация текущего бота восстановлена из кода: хендлеры `/start` (L121), текст→`getBooks` (L181), `^/download\d+$` (L237), callback-роутер (L325) с форматами `{query}####{page}` и `/getfile(orig|zip|epub|mobi){id}`. Поиск `Q(search_title__contains) | Q(authors__search_full_name__contains)` + `StringAgg` авторов; группировка дублей при `SOPDS_DOUBLES_HIDE`. Кэш результатов — классовый `OrderedDict` на 10 запросов / 2 дня. Строки бота — в `opds_catalog/locale/ru/LC_MESSAGES/django.po`.

## Goals / Non-Goals

**Goals:** паритет функций, исправление дефектов, async без блокировок, тестируемость офлайн.

**Non-Goals:** см. proposal.md.

## Decisions

- **PTB 22 + `arbitrary_callback_data`** (встроенный `CallbackDataCache`, maxsize 1024): в кнопки кладутся Python-объекты (`PageRef(query, page)`, `FileRef(book_id, fmt)`), лимит 64 байта снимается без своего хранилища. Альтернатива — свой короткий ID в БД: лишняя таблица. При рестарте пода кэш теряется → `InvalidCallbackData` обрабатывается сообщением «повторите поиск».
- **ORM из async:** сервисный слой синхронный (`telebot/services.py`), вызывается через `sync_to_async(thread_sensitive=False)` с `close_old_connections()` до и после; конкурентность ограничена `concurrent_updates(8)`.
- **Поиск:** `search.books_by_title_or_author(query)` → `values(...)` + Django `Paginator` (count + срез страницы), авторы агрегируются отдельным запросом по id книг страницы (без `StringAgg` по всей выборке). Дубли — группировка по `(search_title, набор авторов)`.
- **Рендер:** `html.escape` для всех полей, сообщение ≤4096 символов (аннотация обрезается с «…»), список ≤ `SOPDS_TELEBOT_MAXITEMS`.
- **Файлы:** `book_files.open_stream/zip_bytes/convert`; если размер > 50 МБ — ссылка на веб-скачивание; `TelegramFileCache(book, fmt, file_id)` — повторная отправка по `file_id` без чтения диска.
- **Троттлинг:** не более N файлов в минуту на чат (in-memory, бот в одной реплике), настройка `SOPDS_TELEBOT_FILES_PER_MIN` (по умолчанию 10).
- **Команда:** `sopds_telebot` строит `Application` и вызывает `run_polling(drop_pending_updates=True, allowed_updates=[MESSAGE, CALLBACK_QUERY])`; без токена — exit code 1 с понятной ошибкой (сейчас exit 0 и тихо).

## Risks / Trade-offs

- [Потеря callback-кэша при рестарте] → сообщение пользователю, поиск повторяется одним сообщением.
- [Открытый доступ] → троттлинг; логирование chat_id без текста запросов.

## Migration Plan

Старый бот останавливается вместе со старым подом при переезде; новый поднимается отдельным Deployment (`telebot.enabled`). Токен переносится в Secret.
