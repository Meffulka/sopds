## Purpose

Defines how the system delivers a book file to a reader — original, zipped or converted — and how it reports missing files and converter failures.

## ADDED Requirements

### Requirement: Deliver book in original or zipped form
The system SHALL deliver a book stored as a plain file, inside a zip archive, or inside an INPX collection archive, either as-is or wrapped in a zip, with a file name derived from the book title (when `SOPDS_TITLE_AS_FILENAME` is enabled) or from the stored file name.

#### Scenario: Book inside zip archive
- **WHEN** a user downloads a book whose file lives inside a zip archive in the library
- **THEN** the original book bytes are returned with the expected file name

#### Scenario: Zipped download
- **WHEN** a user requests the zip variant of an fb2 book
- **THEN** a zip archive containing exactly that book is returned

### Requirement: Converted delivery
The system SHALL convert fb2 books to epub or mobi when the corresponding converter is configured, and MUST pass book paths to the converter as arguments, never through a shell.

#### Scenario: Successful conversion
- **WHEN** a user requests the epub variant of an fb2 book and the converter is configured
- **THEN** an epub file is returned

#### Scenario: Hostile file name
- **WHEN** a book's stored file name contains `$(touch /tmp/pwned)` and a conversion is requested
- **THEN** no command embedded in the name is executed

#### Scenario: Converter hangs
- **WHEN** the converter does not finish within `SOPDS_CONVERT_TIMEOUT` seconds
- **THEN** the converter is terminated, the user gets an error response, and no temporary files remain

### Requirement: Missing files reported as not found
When the book record or its file is missing, the system SHALL respond with "not found" instead of a server error.

#### Scenario: File removed from library
- **WHEN** a book's file has been deleted from the library and a user downloads it
- **THEN** the response status is 404

### Requirement: Concurrent conversions are isolated
Concurrent conversions of books with the same file name SHALL NOT interfere with each other.

#### Scenario: Same book converted twice at once
- **WHEN** two conversions of the same book run concurrently
- **THEN** both return a valid epub
