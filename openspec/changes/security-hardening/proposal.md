## Why

Каталог опубликован в интернет (`sopds.puzihome.duckdns.org`), а часть эндпоинтов отдаёт содержимое книг без проверки авторизации, и кэш шаблона главной страницы общий для всех пользователей. Это нужно закрыть до переезда на новый деплой.

## What Changes

- Проверка авторизации (web-сессия или OPDS Basic) при `SOPDS_AUTH=True` на `ConvertFB2` (`opds_catalog/dl.py:447`), `ViewHtml` (`dl.py:252`), `Cover` (`dl.py:329`), `Thumbnail` (`dl.py:443`) — как у `Download`.
- Ключ фрагментного кэша `sopds_web_backend/templates/sopds_main.html:48` включает пользователя (или кэш убирается); `vary_on_headers("Accept-Language")` вместо `HTTP_ACCEPT_LANGUAGE`.
- `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` из env (часть `modernize-runtime`, здесь — тесты на поведение).
- Явно вне scope: SQL-инъекция в алфавитной навигации закрывается в `fix-search-yo-normalization`, `shell=True` в конвертации — в `book-files-service`.

## Capabilities

### New Capabilities
- `content-access-control`: какие эндпоинты требуют аутентификации и как ведут себя без неё.
- `page-cache-isolation`: кэшированные фрагменты страниц не смешивают данные разных пользователей и языков.

### Modified Capabilities

## Impact

- Код: `opds_catalog/dl.py`, `opds_catalog/urls.py`, `sopds_web_backend/templates/sopds_main.html`, `sopds_web_backend/views.py` (декораторы `vary_on_headers`).
- OPDS-клиенты уже передают Basic-авторизацию — для них поведение не меняется.

## Non-goals

- Ролевая модель, rate limiting веба, 2FA.

## Risks / rollback

- Какой-то OPDS-клиент запрашивает обложки без авторизации → 401 и пустые обложки. Проверить на используемых читалках; при проблеме — настройка `SOPDS_COVER_PUBLIC` (по умолчанию False). Откат — revert коммита.
