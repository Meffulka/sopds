## Purpose

Lets people find books in the home library and receive them in Telegram: search by title or author, browse result pages, open a book card and download it in the available formats.

## ADDED Requirements

### Requirement: Greeting and help
The bot SHALL answer `/start` and `/help` with a short instruction on how to search.

#### Scenario: Start command
- **WHEN** a user sends `/start`
- **THEN** the bot replies with a greeting and the search instruction

### Requirement: Search by title or author
The bot SHALL treat any non-command text of at least 3 characters as a search query matching book titles or author names (case and "е/ё"-insensitive) and SHALL reply with a single message listing one page of results.

#### Scenario: Results found
- **WHEN** a user sends "елка" and the catalog contains "Ёлка"
- **THEN** the bot replies with one message listing "Ёлка" with its authors and a download link

#### Scenario: Query too short
- **WHEN** a user sends "ab"
- **THEN** the bot asks for a longer query and does not search

#### Scenario: Nothing found
- **WHEN** a query matches no books
- **THEN** the bot replies that nothing was found

#### Scenario: Unknown command
- **WHEN** a user sends an unknown command such as `/foo`
- **THEN** it is not treated as a search query

### Requirement: Result pagination
When results exceed one page the bot SHALL show navigation buttons; every page SHALL contain distinct books, no book SHALL appear on two pages, and no empty page SHALL be reachable.

#### Scenario: Next page
- **WHEN** a search has 25 results with 10 per page and the user presses "next" on page 1
- **THEN** the message is edited to show results 11–20 and the page indicator reads 2 of 3

#### Scenario: Exact multiple of page size
- **WHEN** a search has exactly 20 results with 10 per page
- **THEN** the navigation shows 2 pages

#### Scenario: Long Cyrillic query
- **WHEN** a user searches with a 60-character Cyrillic query that has several pages of results
- **THEN** the results and navigation buttons are shown and navigation works

#### Scenario: Stale buttons after restart
- **WHEN** a user presses a navigation button created before the bot restarted
- **THEN** the bot replies that the search has expired and asks to repeat it

### Requirement: Book card
The bot SHALL show, for `/download<id>`, a book card with title, authors and annotation, and buttons for the original format, zip (unless the format is epub or mobi), and epub/mobi for fb2 books when the converters are configured.

#### Scenario: fb2 book card
- **WHEN** a user opens the card of an fb2 book and both converters are configured
- **THEN** the card offers FB2, FB2.ZIP, EPUB and MOBI buttons

#### Scenario: Special characters
- **WHEN** a book title or annotation contains `<`, `>` or `&`
- **THEN** the card is delivered and displays those characters literally

#### Scenario: Very long annotation
- **WHEN** a book annotation is longer than Telegram's message limit
- **THEN** the card is delivered with the annotation truncated

#### Scenario: INPX book annotation
- **WHEN** a user opens the card of a book imported from an INPX collection
- **THEN** the card shows the real annotation, not a placeholder

#### Scenario: Unknown book id
- **WHEN** a user sends `/download999999999` for a non-existent book
- **THEN** the bot replies that the book was not found

### Requirement: File delivery
The bot SHALL send the selected variant of the book as a document, SHALL acknowledge every button press, and SHALL send a web download link instead of the file when the file exceeds the Telegram bot upload limit.

#### Scenario: Download epub
- **WHEN** a user presses the EPUB button of an fb2 book
- **THEN** the bot sends an `.epub` document and the button stops showing a loading state

#### Scenario: File too large
- **WHEN** the requested file is larger than 50 MB
- **THEN** the bot replies with a web download link

#### Scenario: Repeated download
- **WHEN** the same book variant was already sent once
- **THEN** it is re-sent without reading the library file again

#### Scenario: Missing file
- **WHEN** the book file is missing from the library
- **THEN** the bot replies with an error message instead of failing silently

### Requirement: Open access with throttling
The bot SHALL serve any Telegram user without authorization and SHALL limit file deliveries per chat to `SOPDS_TELEBOT_FILES_PER_MIN` per minute.

#### Scenario: Any user can search
- **WHEN** a Telegram user unknown to the catalog sends a query
- **THEN** the bot returns search results

#### Scenario: Throttling
- **WHEN** a chat requests more files per minute than the configured limit
- **THEN** the extra requests get a "try again later" reply

### Requirement: Token configuration
The bot SHALL read its token from `TELEGRAM_BOT_TOKEN`, falling back to the `SOPDS_TELEBOT_API_TOKEN` setting, and MUST exit with a non-zero status when neither is set.

#### Scenario: No token
- **WHEN** the bot starts without a token
- **THEN** it exits with a non-zero status and an explanatory log line
