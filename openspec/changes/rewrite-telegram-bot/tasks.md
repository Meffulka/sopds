## 1. Каркас app

- [x] 1.1 App `telebot/` в `INSTALLED_APPS`, зависимость `python-telegram-bot[callback-data]` 22.x
- [x] 1.2 Тест: команда без токена → exit 1; токен из env приоритетнее constance
- [x] 1.3 `telebot/app.py` (`ApplicationBuilder`, `arbitrary_callback_data`, `concurrent_updates`) и команда `sopds_telebot` (foreground, `run_polling`); удалить старый `sopds_telebot.py`

## 2. Сервисы (sync, с БД)

- [x] 2.1 Тесты поиска: «е/ё», title OR author, пагинация (25 и 20 результатов), отсутствие пересечений страниц, группировка дублей
- [x] 2.2 `telebot/services.py`: `search_page(query, page)`, `book_card(id)` с INPX-аннотацией, авторы страницы одним запросом
- [x] 2.3 Модель `TelegramFileCache` + миграция; тесты кэша `file_id`

## 3. Рендер и хендлеры

- [x] 3.1 Тесты рендера: экранирование `<>&`, обрезка до 4096, набор кнопок по формату/конвертерам
- [x] 3.2 `telebot/rendering.py`
- [x] 3.3 Офлайн-тесты хендлеров (мок `Bot`, `Update.de_json`): `/start`, `/help`, короткий запрос, неизвестная команда, поиск, пагинация, устаревшая кнопка, карточка, неизвестный id
- [x] 3.4 `telebot/handlers.py` + `error_handler`; `answer_callback_query` во всех callback

## 4. Выдача файлов

- [x] 4.1 Тесты: отправка оригинала/zip/epub, >50 МБ → ссылка, отсутствующий файл, троттлинг
- [x] 4.2 Реализация через `book_files`; `SOPDS_TELEBOT_FILES_PER_MIN`

## 5. i18n и проверка

- [x] 5.1 Обновить `django.po` (ru) для строк бота, `compilemessages`
- [ ] 5.2 `pytest`/`ruff` зелёные; ручной прогон с тестовым ботом против compose-стенда (pytest/ruff green; ручной прогон с настоящим тестовым ботом — за владельцем, токена в окружении агента нет)
- [x] 5.3 `openspec validate rewrite-telegram-bot --strict`
