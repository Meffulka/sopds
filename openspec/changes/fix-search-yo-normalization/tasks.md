## 1. Нормализация

- [x] 1.1 Тесты `normalize_search`: регистр, «ё/Ё», NFD (е + U+0308), `None`/пустая строка, идемпотентность
- [x] 1.2 `opds_catalog/search.py` с `normalize_search`
- [x] 1.3 Тесты сканирования: книга/автор/серия с «Ё» сохраняются с «Е» в поисковых колонках (файл, zip, inpx)
- [x] 1.4 Применить нормализацию в `opdsdb.py` (`addbook`, `addauthor`, `addseries`)

## 2. Поисковые запросы

- [ ] 2.1 Тесты OPDS и web: режимы `m`/`b`/`e` для книг, авторов, серий с «е/ё» в запросе и в данных; режим дублей `d`
- [ ] 2.2 Query-хелперы в `search.py`; перевести `feeds.py` (SearchBooksFeed, SearchAuthorsFeed, SearchSeriesFeed) и `views.py` (SearchBooksView, SearchAuthorsView, SearchSeriesView) на них

## 3. Алфавитная навигация

- [ ] 3.1 Тесты: слияние «Ё»→«Е», инъекция `' OR 1=1 --`, литеральный `%`, неизвестный `lang` → 404, web-алфавит в нижнем регистре
- [ ] 3.2 Переписать BooksFeed/AuthorsFeed/SeriesFeed и BooksView/AuthorsView/SeriesView на ORM (`Substr`+`Count`, параметры)

## 4. Миграции данных и индексы

- [ ] 4.1 Тест миграции: строки с «Ё» до миграции находятся после неё
- [ ] 4.2 `0002_normalize_search_yo` (замороженный `Replace`), noop reverse
- [ ] 4.3 `sopds_util renormalize` (батчи) + тест
- [ ] 4.4 `0003_search_trgm_indexes`: `TrigramExtension`, `AddIndexConcurrently` GIN `gin_trgm_ops` на трёх колонках; проверить `EXPLAIN` для `contains`

## 5. Проверка

- [ ] 5.1 `pytest`/`ruff` зелёные
- [ ] 5.2 На копии прод-дампа: время миграции, «елка»/«ёлка», «королев»/«королёв» в web и OPDS-клиенте
- [ ] 5.3 `openspec validate fix-search-yo-normalization --strict`
