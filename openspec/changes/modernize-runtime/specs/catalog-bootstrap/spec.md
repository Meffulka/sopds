## Purpose

Guarantees that preparing a database for SOPDS (schema, reference data, admin user, base settings) is repeatable and never destroys catalog or user data.

## ADDED Requirements

### Requirement: Idempotent initialization
The system SHALL provide a single initialization command that applies schema migrations, loads the genre reference data only when no genres exist, creates the administrator only when no such user exists, and sets base settings only when they are absent.

#### Scenario: Fresh database
- **WHEN** the initialization command runs against an empty database with `SOPDS_SU_NAME`, `SOPDS_SU_PASS`, `SOPDS_ROOT_LIB` set
- **THEN** the schema is created, genres are loaded, the administrator can log in and `SOPDS_ROOT_LIB` equals the provided value

#### Scenario: Repeated run on populated database
- **WHEN** the initialization command runs against a database that already contains books, bookshelves and changed settings
- **THEN** book, author, series, bookshelf and settings data are unchanged after the run

### Requirement: No destructive bootstrap
The initialization path MUST NOT delete catalog or bookshelf data under any combination of inputs.

#### Scenario: Missing marker files
- **WHEN** a new container starts without any marker files from previous runs
- **THEN** no catalog or bookshelf rows are deleted
