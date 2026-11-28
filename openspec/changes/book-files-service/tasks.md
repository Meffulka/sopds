## 1. Характеризация

- [x] 1.1 Тесты текущего поведения `Download`/`ConvertFB2`/`ViewHtml` на `tests/data`: обычный файл, zip, inpx, имя файла (`SOPDS_TITLE_AS_FILENAME` вкл/выкл)

## 2. Сервис

- [x] 2.1 Тесты сервиса: resolve для CAT_NORMAL/ZIP/INP, поток байтов, zip-обёртка, отсутствующий файл → `BookFileNotFound`
- [x] 2.2 `opds_catalog/services/book_files.py`: `resolve`, `open_stream`, `zip_bytes`, `file_name`
- [ ] 2.3 Тесты конвертации: успех (фейковый конвертер-скрипт), враждебное имя файла, таймаут, ненулевой код, параллельные конверсии, отсутствие temp-хвостов
- [ ] 2.4 `convert(book, fmt)`: `subprocess.run([conv, src, dst], timeout=SOPDS_CONVERT_TIMEOUT, check=True)` в `TemporaryDirectory`; ключ constance `SOPDS_CONVERT_TIMEOUT`

## 3. Перевод вьюх

- [ ] 3.1 `Download`, `ConvertFB2`, `ViewHtml` на сервис + `FileResponse`; 404 при отсутствии; удалить `getFileData*` и дубли

## 4. Проверка

- [ ] 4.1 `pytest`/`ruff` зелёные; характеризационные тесты из 1.1 не изменились
- [ ] 4.2 `openspec validate book-files-service --strict`
