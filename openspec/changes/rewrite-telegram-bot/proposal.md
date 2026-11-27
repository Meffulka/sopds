## Why

Бот (`opds_catalog/management/commands/sopds_telebot.py`, 410 строк) написан на python-telegram-bot 13.5, который не работает на Python ≥3.13 (`imghdr`) и не поддерживается. В нём около 25 дефектов: пагинация дублирует книги и даёт пустые страницы, `callback_data` с кириллическим запросом длиннее ~29 символов роняет выдачу, нет HTML-экранирования (символы `&`/`<` ломают сообщения), аннотации длиннее 4096 символов делают книгу нескачиваемой, кнопки «крутятся» вечно, все запросы обрабатываются последовательно в одном потоке, авторизация по @username небезопасна.

## What Changes

- Новый Django-app `telebot/` на python-telegram-bot 22 (async `Application`), запуск `manage.py sopds_telebot` в foreground (long polling).
- Сохраняется функциональность: `/start`, поиск по тексту (название ИЛИ автор), карточка книги `/download<id>`, кнопки скачивания (оригинал, zip, epub, mobi), постраничная навигация.
- Новое: `/help`; одно сообщение на поиск; корректная пагинация; экранирование; обрезка аннотаций; реальные INPX-аннотации вместо `NotYet`; ответ на каждое нажатие кнопки; обработчик ошибок; лимит 50 МБ → ссылка на веб; кэш `file_id`; троттлинг отправки файлов.
- **BREAKING**: авторизация удаляется — бот открыт всем (решение владельца); `SOPDS_TELEBOT_AUTH` больше не используется.
- Токен из env `TELEGRAM_BOT_TOKEN` (Secret), фолбэк — constance `SOPDS_TELEBOT_API_TOKEN`.
- Поиск через общий модуль `opds_catalog/search.py` (е/ё), файлы — через `book-files-service`.

## Capabilities

### New Capabilities
- `telegram-bot`: поиск и выдача книг через Telegram-бота.

### Modified Capabilities

## Impact

- Код: новый `telebot/` (app, handlers, services, rendering, models `TelegramFileCache`), удаление старой команды; locale `ru`.
- Зависимости: `python-telegram-bot[callback-data]` 22.x.
- Зависит от changes: `modernize-runtime`, `fix-search-yo-normalization`, `book-files-service`.

## Non-goals

- Webhook-режим, inline-режим, авторизация пользователей, новые функции сверх перечисленных.

## Risks / rollback

- Открытый бот могут найти и массово выкачивать книги → троттлинг отправки файлов на чат; при злоупотреблении — включить фильтр по Telegram ID отдельной change. Откат — `telebot.enabled=false` в чарте.
