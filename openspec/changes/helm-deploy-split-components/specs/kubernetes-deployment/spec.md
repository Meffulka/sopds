## Purpose

Describes how SOPDS is installed and operated on Kubernetes: one component per pod, single-instance background workers, safe initialization, read-only library access and upgrades without data loss.

## ADDED Requirements

### Requirement: One component per pod
The deployment SHALL run the web server, the library scanner and the Telegram bot as separate workloads that can be restarted, scaled and updated independently, and SHALL allow disabling the bot.

#### Scenario: Bot crash
- **WHEN** the bot process exits unexpectedly
- **THEN** only the bot pod restarts and the web interface stays available

#### Scenario: Bot disabled
- **WHEN** the release is installed with the bot disabled
- **THEN** no bot workload exists

### Requirement: Single-instance background workers
The deployment MUST never run more than one scanner instance or more than one bot instance at the same time, including during upgrades.

#### Scenario: Upgrade of scanner
- **WHEN** the release is upgraded
- **THEN** the old scanner pod terminates before the new scanner pod starts

### Requirement: Initialization before rollout
Each install and upgrade SHALL run the idempotent initialization (schema migrations, reference data, admin user) before new application pods start, and SHALL stop the rollout if initialization fails.

#### Scenario: Failing migration
- **WHEN** the initialization fails during an upgrade
- **THEN** the upgrade is reported as failed and the previously running pods keep serving

### Requirement: Read-only library
All components SHALL access the book library read-only at the same mount path.

#### Scenario: Write attempt
- **WHEN** any component attempts to write inside the library mount
- **THEN** the write fails and library files are unchanged

### Requirement: Health-driven traffic
The web workload SHALL receive traffic only when its readiness check passes and SHALL be restarted when its liveness check fails.

#### Scenario: Database outage
- **WHEN** the database becomes unreachable
- **THEN** the web pod is marked not ready but is not restarted

### Requirement: External secrets
The deployment SHALL take the secret key, database password, administrator password and bot token from an existing Kubernetes Secret and MUST NOT render secret values into the chart output.

#### Scenario: Template rendering
- **WHEN** the chart is rendered with `helm template`
- **THEN** the output contains references to the existing Secret and no secret values

### Requirement: Public endpoint over HTTPS
The deployment SHALL expose the web interface and OPDS on the configured host over HTTPS with a certificate issued by the configured issuer, redirecting HTTP to HTTPS.

#### Scenario: HTTP request
- **WHEN** a client requests `http://<host>/opds/`
- **THEN** it is redirected to `https://<host>/opds/`
