## Purpose

Ensures that book content, conversions, previews and covers are only served to authenticated users whenever catalog authentication is enabled.

## ADDED Requirements

### Requirement: Authenticated access to book content
When `SOPDS_AUTH` is enabled, the system MUST require an authenticated web session or valid OPDS Basic credentials for downloading, converting, HTML-previewing a book, and for its cover and thumbnail.

#### Scenario: Anonymous conversion request
- **WHEN** an anonymous client requests `/opds/convert/<id>/epub/` with `SOPDS_AUTH` enabled
- **THEN** the response status is 401 and no book content is returned

#### Scenario: Anonymous preview request
- **WHEN** an anonymous client requests `/opds/view_html/<id>/` with `SOPDS_AUTH` enabled
- **THEN** the response status is 401 or a redirect to the login page

#### Scenario: OPDS client with credentials
- **WHEN** an OPDS client sends valid Basic credentials for a cover request
- **THEN** the cover image is returned with status 200

#### Scenario: Authentication disabled
- **WHEN** `SOPDS_AUTH` is disabled
- **THEN** content endpoints are served without credentials
