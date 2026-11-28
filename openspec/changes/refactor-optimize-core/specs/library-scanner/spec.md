## ADDED Requirements

### Requirement: Failure isolation within a scan
A failure while processing one file, archive or INPX collection SHALL NOT discard books already imported from other files in the same scan.

#### Scenario: Corrupt archive in the middle of a scan
- **WHEN** the library contains a corrupt zip archive between valid ones
- **THEN** books from the valid archives are present after the scan and the corrupt archive is reported in the log

### Requirement: Logical deletion setting honored
When `SOPDS_DELETE_LOGICAL` is enabled, books whose files disappeared SHALL be marked unavailable instead of being deleted.

#### Scenario: File removed with logical deletion
- **WHEN** a book file is removed from the library and `SOPDS_DELETE_LOGICAL` is enabled
- **THEN** after the next scan the book still exists but is hidden from listings
