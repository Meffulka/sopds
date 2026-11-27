# Project Instructions for AI Agents

This file provides instructions and context for AI coding agents working on this project.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:970c3bf2 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   bd dolt push
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->


## Build & Test

Target workflow (introduced by OpenSpec change `modernize-runtime`; until then the legacy stack has no runner):

```bash
uv sync                                   # deps from pyproject.toml/uv.lock
docker compose -f docker-compose.test.yml up -d postgres
uv run pytest                             # pytest-django against PostgreSQL
uv run ruff check .
helm lint deploy/helm/sopds && helm template deploy/helm/sopds | kubeconform -strict
openspec validate --all --strict
```

## Architecture Overview

Django OPDS catalog. Apps: `opds_catalog` (models, scanner `sopdscan.py`/`opdsdb.py`, OPDS feeds `feeds.py`, downloads `dl.py`),
`sopds_web_backend` (web UI), `book_tools` (format parsers), `telebot` (planned, PTB 22). Runtime settings in django-constance (DB).
Target deployment: Helm chart `deploy/helm/sopds` — web / scanner / telebot pods + init Job, PostgreSQL in CNPG cluster `pg-home`.
Cluster-level infra lives in a separate repo `homelab-k3s`. Plan: openspec/changes/* (one change = one beads epic).

## Conventions & Patterns

- Spec-driven: read the OpenSpec change (proposal/design/specs/tasks) before coding; claim the matching beads issue.
- TDD with pytest-django on real PostgreSQL, >=80% coverage on changed code; conventional commits; one branch per change.
- kubectl/helm against the homelab cluster ALWAYS with `--context k3s` / `--kube-context k3s` (default context is a work cluster).
- Never run cluster-changing commands without explicit owner approval in the moment.
