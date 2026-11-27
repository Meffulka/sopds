## Purpose

Gives the orchestrator cheap, side-effect-free endpoints to decide whether the web component is alive and ready to receive traffic.

## ADDED Requirements

### Requirement: Liveness endpoint
The web component SHALL expose `GET /healthz` returning 200 without touching the database, authentication or locale handling.

#### Scenario: Database unavailable
- **WHEN** the database is unreachable and `/healthz` is requested
- **THEN** the response status is 200

#### Scenario: Authentication enabled
- **WHEN** `SOPDS_AUTH` is enabled and `/healthz` is requested without credentials
- **THEN** the response status is 200 and no session is created

### Requirement: Readiness endpoint
The web component SHALL expose `GET /readyz` returning 200 when the database answers a trivial query and 503 otherwise.

#### Scenario: Database reachable
- **WHEN** the database accepts connections and `/readyz` is requested
- **THEN** the response status is 200

#### Scenario: Database unavailable
- **WHEN** the database is unreachable and `/readyz` is requested
- **THEN** the response status is 503
