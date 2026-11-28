## 1. Авторизация контента

- [x] 1.1 Тесты: анонимный запрос к convert/view_html/cover/thumbnail при `SOPDS_AUTH=True` → 401/редирект; с Basic/сессией → 200; при `SOPDS_AUTH=False` → 200
- [x] 1.2 Общий декоратор авторизации (web-сессия или OPDS Basic) и применение к `ConvertFB2`, `ViewHtml`, `Cover`, `Thumbnail`

## 2. Изоляция кэша

- [x] 2.1 Тесты: два пользователя подряд видят каждый свою полку; ru/en рендерятся раздельно
- [x] 2.2 Ключ кэша фрагмента с `user.pk` и языком (или удаление `{% cache %}`); `vary_on_headers("Accept-Language")`

## 3. Проверка

- [ ] 3.1 `pytest` + `ruff` зелёные; ручная проверка в OPDS-читалке (обложки с авторизацией грузятся) — pytest/ruff зелёные; ручная проверка в читалке ожидает владельца
- [x] 3.2 `openspec validate security-hardening --strict`
