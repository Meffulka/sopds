## Purpose

Describes the long-running library scanner process: when it scans, how a manual scan is triggered, and how it behaves after failures.

## ADDED Requirements

### Requirement: Scheduled scanning
The scanner SHALL run as a foreground process and scan the library on the schedule defined by the `SOPDS_SCAN_SHED_MIN`, `SOPDS_SCAN_SHED_HOUR`, `SOPDS_SCAN_SHED_DAY`, `SOPDS_SCAN_SHED_DOW` settings, picking up schedule changes without a restart.

#### Scenario: Schedule changed in admin
- **WHEN** an administrator changes the scan schedule settings
- **THEN** the next scan starts according to the new schedule within 10 minutes, without restarting the scanner

### Requirement: Manual scan trigger
The scanner SHALL start a scan when `SOPDS_SCAN_START_DIRECTLY` is set to true and SHALL reset the flag to false.

#### Scenario: Manual trigger
- **WHEN** an administrator sets `SOPDS_SCAN_START_DIRECTLY` to true
- **THEN** a scan starts within 10 minutes and the flag reads false afterwards

### Requirement: Recovery after failed scan
A failed scan MUST NOT prevent subsequent scans.

#### Scenario: Exception during scan
- **WHEN** a scan aborts with an unexpected error
- **THEN** the error is logged and the next scheduled or manual scan runs normally

### Requirement: Database reconnect
The scanner SHALL recover from a dropped database connection between scans without a restart.

#### Scenario: Database restarted between scans
- **WHEN** the database restarts while the scanner is idle
- **THEN** the next scan connects successfully
