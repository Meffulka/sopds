## Purpose

Defines how every SOPDS process obtains configuration and secrets from its environment and which safe defaults apply in production.

## ADDED Requirements

### Requirement: Configuration from environment
The system SHALL read database connection, time zone, allowed hosts, trusted origins and debug mode from environment variables, and SHALL apply documented defaults for every optional variable instead of failing on a missing one.

#### Scenario: Optional variable missing
- **WHEN** a process starts without `DB_PORT` or `TIME_ZONE` set
- **THEN** it starts with the default port 5432 and time zone `UTC`

#### Scenario: Database settings provided
- **WHEN** `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASS` are set
- **THEN** all components connect to that PostgreSQL database

### Requirement: Mandatory secret key
The system MUST refuse to start when `SECRET_KEY` is not provided and MUST NOT fall back to a key stored in the repository or generated per container.

#### Scenario: Secret key missing
- **WHEN** any component starts without `SECRET_KEY`
- **THEN** it exits with a non-zero status and an error message naming the variable

#### Scenario: Sessions survive restarts
- **WHEN** the web component is restarted or scaled with the same `SECRET_KEY`
- **THEN** existing user sessions remain valid

### Requirement: Production-safe defaults
The system SHALL run with debug mode disabled unless `DEBUG=true` is explicitly set, and SHALL serve static assets without debug mode.

#### Scenario: Error page in production
- **WHEN** a request fails with a server error and `DEBUG` is not set
- **THEN** the response does not contain stack traces or settings

#### Scenario: Static assets without debug
- **WHEN** a browser requests `/static/images/favicon.ico` with debug disabled
- **THEN** the asset is returned with status 200

### Requirement: Logs to standard output
Every component SHALL write its logs to standard output/error and SHALL NOT require writable log or pid file locations.

#### Scenario: Read-only filesystem
- **WHEN** a component runs with a read-only root filesystem and writable `/tmp` and `/sopds/tmp`
- **THEN** it starts and its log lines appear in the container log stream
