## Purpose

Defines paginated browsing of the catalog (books, authors, series, genres, catalogs) in OPDS and the web UI: correct page boundaries and bounded cost per page.

## ADDED Requirements

### Requirement: Correct pagination
Paginated listings SHALL show each item exactly once across pages, SHALL NOT expose empty pages, and SHALL report the exact number of pages.

#### Scenario: Exact multiple of page size
- **WHEN** a listing has exactly 120 items and the page size is 60
- **THEN** there are exactly 2 pages and both are full

#### Scenario: Mixed catalogs and books
- **WHEN** a catalog folder contains sub-catalogs and books spanning several pages
- **THEN** no sub-catalog or book appears on more than one page

### Requirement: Bounded queries per page
Rendering one page of a listing SHALL use a number of database queries that does not grow with the number of items on the page.

#### Scenario: Book listing page
- **WHEN** an OPDS or web book listing page with 60 books, each with authors, genres and series, is rendered
- **THEN** it uses at most 15 database queries

#### Scenario: Any web page
- **WHEN** any web page is rendered for a user with 20 books on the bookshelf
- **THEN** the common page context uses at most 5 database queries and performs no writes

### Requirement: No side effects on read
Rendering pages SHALL NOT read book archives or modify the database.

#### Scenario: Book without annotation loaded
- **WHEN** a page lists an INPX book whose annotation was not yet extracted
- **THEN** the page renders without opening library archives and without database writes
