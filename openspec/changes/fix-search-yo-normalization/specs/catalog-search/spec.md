## Purpose

Defines how users find books, authors and series in the catalog through OPDS, the web UI and the Telegram bot, including alphabet navigation, independent of letter case and of the Russian letters "е"/"ё".

## ADDED Requirements

### Requirement: Case and yo-insensitive search
Search by book title, author name and series name SHALL treat upper/lower case as equal and SHALL treat "е" and "ё" (and "Е"/"Ё") as the same letter, in substring, prefix and exact match modes, across OPDS, web and bot.

#### Scenario: Query without yo finds title with yo
- **WHEN** the catalog contains the book "Ёлка" and a user searches books for "елка"
- **THEN** the book "Ёлка" is in the results

#### Scenario: Query with yo finds title without yo
- **WHEN** the catalog contains the book "Елка" and a user searches books for "ёлка"
- **THEN** the book "Елка" is in the results

#### Scenario: Author search
- **WHEN** the catalog contains author "Королёв Сергей" and a user searches authors for "королев"
- **THEN** that author is in the results

#### Scenario: Series prefix search
- **WHEN** the catalog contains series "Ёжик в тумане" and a user opens series starting with "ЕЖ"
- **THEN** that series is listed

### Requirement: Existing catalog data searchable after upgrade
Books, authors and series imported before this change SHALL become findable with "е"/"ё"-insensitive queries without rescanning the library.

#### Scenario: Pre-existing row with yo
- **WHEN** a book titled "Ёлка" was scanned before the upgrade and the upgrade migrations have run
- **THEN** searching for "елка" returns it

### Requirement: Alphabet navigation merges yo into ye
Alphabet navigation for books, authors and series SHALL group entries starting with "Ё" under "Е".

#### Scenario: Letter buckets
- **WHEN** the catalog has titles "Ёлка" and "Ель" and a user opens the Cyrillic alphabet for books
- **THEN** there is no separate "Ё" entry and the "Е" entry counts both titles

### Requirement: Alphabet input is treated as data
Characters supplied to alphabet navigation MUST be used only as a literal prefix; quotes, `%`, `_` and SQL fragments MUST NOT alter the query.

#### Scenario: Malicious prefix
- **WHEN** a client requests the alphabet view with the prefix `' OR 1=1 --`
- **THEN** the response is a normal (possibly empty) listing and no SQL error occurs

#### Scenario: Wildcard characters
- **WHEN** a client requests the alphabet view with the prefix `%`
- **THEN** only titles literally starting with "%" are counted

#### Scenario: Unknown language code
- **WHEN** a client requests the alphabet view with an unknown `lang` value
- **THEN** the response status is 404, not 500
