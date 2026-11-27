## Context

Поисковые колонки заполняются только в `opdsdb.py` (`addbook` L233, `addauthor` L246 — лишь при создании через `get_or_create`, `addseries` L263). Рескан не исправляет существующие строки: `findbook` пропускает известные книги. Запросы — `__contains/__startswith/=` по `.upper()`-строке в `feeds.py` (L401-409, 654-658, 724-728), `views.py` (L120-126, 295-299, 341-345); алфавит — raw SQL с `%`-подстановкой (`feeds.py:865-991`, `views.py:446-530`). Индексы на колонках — btree + `varchar_pattern_ops` (из `0001`), подходят только для префиксного поиска.

## Goals / Non-Goals

**Goals:** одинаковый результат поиска для «е» и «ё» во всех интерфейсах; отсутствие строкового SQL; приемлемая скорость `contains`.

**Non-Goals:** см. proposal.md.

## Decisions

- **Нормализация в хранимых колонках**, а не на лету в SQL (`translate(col,'Ё','Е')`): сохраняет работу существующих btree/pattern-индексов и алфавитных бакетов. Альтернатива — функциональные индексы по `translate()` — сложнее и ломает `startswith`.
- `normalize_search(s) = unicodedata.normalize('NFC', s or '').upper().replace('Ё', 'Е')`; пробелы не схлопываются (иначе меняются префиксы алфавита). Функция без зависимостей от Django, в `opds_catalog/search.py`.
- **Миграция заморожена** (не импортирует `normalize_search`): `Model.objects.filter(col__contains='Ё').update(col=Replace(F(col), Value('Ё'), Value('Е')))`. Полный пересчёт (NFD-случаи) — отдельная команда `sopds_util renormalize`, батчами по 5000.
- **Алфавит через ORM:** `qs.filter(col__startswith=prefix).annotate(p=Substr(col, 1, n)).values('p').annotate(cnt=Count('id')).order_by('p')`; `lang_code` фильтруется параметром; неизвестный `lang` → 404 вместо KeyError.
- **pg_trgm:** `TrigramExtension()` + `GinIndex(fields=[col], opclasses=['gin_trgm_ops'])` через `AddIndexConcurrently` (миграция `atomic = False`). Альтернатива — без индекса: seq scan по книгам на каждый запрос бота/поиска.

## Risks / Trade-offs

- [Ё-бакеты в алфавите исчезнут] → ожидаемо и описано в спеке.
- [CREATE EXTENSION без прав] → в CNPG БД `sopds` создаётся с extension `pg_trgm` декларативно (homelab `pg-home-18`); миграция использует `CREATE EXTENSION IF NOT EXISTS`.

## Migration Plan

Миграции выполняются init-Job при переезде (`helm-deploy-split-components`). Откат кода не требует отката данных: нормализованные колонки работают и со старым кодом (он просто не находит «ё» в запросе — как и раньше).
