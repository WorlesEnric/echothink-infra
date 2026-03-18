# EchoThink Infra Tests

This test tree is organized to keep storage contracts, service components, workflows, and eventual end-to-end coverage separate.

## Package Layout

The long-term target is roughly 12 independently runnable test packs:

1. `contract/pkg00_postgres_contract`
   Covers PostgreSQL schema, enums, extensions, and index guarantees relied on by app code.
2. `contract/pkg01_stateful_store_contract`
   Covers app-to-database behavior that depends on JSONB, trigram search, and canonical state reconciliation.
3. `component/pkg02_supabase_component`
   Covers Supabase auth, REST, storage, and metadata integration contracts.
4. `component/pkg03_litellm_component`
   Covers model gateway health, routing, and credential handling.
5. `component/pkg04_dify_component`
   Covers Dify app orchestration, API handoff, and configuration surfaces.
6. `component/pkg05_hatchet_component`
   Covers workflow trigger, run status polling, and execution callback surfaces.
7. `component/pkg06_graphiti_component`
   Covers entity and episode projection into the graph service.
8. `component/pkg07_langfuse_component`
   Covers trace and observation emission for LLM calls.
9. `component/pkg08_n8n_component`
   Covers webhook dispatch and workflow invocation expectations.
10. `component/pkg09_outline_component`
    Covers webhook normalization and document-sync integration surfaces.
11. `component/pkg10_gitlab_component`
    Covers issue, merge request, push, and pipeline ingestion paths.
12. `component/pkg11_taskcenter_component`
    Covers Task Center API, planner, executor, and event/entity/task lifecycle behavior.

`workflow/` will hold cross-service flows once component coverage is stable, and `e2e/` can layer browser and operator journeys on top.

## Current Scope

This first pass implements the reusable Python/Docker test base plus three concrete packs:

- `contract/pkg00_postgres_contract`
- `contract/pkg01_stateful_store_contract`
- `component/pkg11_taskcenter_component`

## Running

Create a local test environment and install dependencies:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Run the initial packs:

```bash
python -m pytest tests/contract
python -m pytest tests/component/pkg11_taskcenter_component
python -m pytest
```

These tests require a running Docker daemon because PostgreSQL is provisioned through `testcontainers`.

## What The Current 10 Tests Prove

1. PostgreSQL extensions exist.
   Confirms `pg_trgm` and `uuid-ossp` are available before application code depends on them.
2. Taskcenter schema objects exist.
   Confirms core tables, indexes, and enums from the migration are present.
3. EntityResolver matches by compound locator.
   Confirms an incoming observation can resolve to an existing entity through structured identifiers like `project + iid`.
4. EntityResolver uses trigram fuzzy matching.
   Confirms typo-tolerant or near-match names can still resolve to an existing entity through PostgreSQL trigram search.
5. OutlineAdapter normalizes a document update webhook.
   Confirms an Outline webhook is converted into the internal `ObservationEnvelope` shape Taskcenter expects.
6. DispatchPlanner only dispatches runnable tasks.
   Confirms tasks with succeeded dependencies are dispatched, blocked tasks stay pending, and target routing is chosen correctly.
7. DispatchExecutor records an acknowledged delivery attempt.
   Confirms a successful outbound dispatch writes a `DispatchAttempt` and updates dispatch state.
8. DispatchExecutor records a failed delivery attempt.
   Confirms a failed outbound dispatch still records the attempt and moves the dispatch into a failed state.
9. Outline webhook ingestion persists the full chain.
   Confirms webhook ingestion creates an event, entity, alias, observation, and link row together.
10. Event ingest reuses an existing entity.
    Confirms repeated observations of the same external object append events and aliases without duplicating the canonical entity.

## Reading Live Logs

Run with standard live logging:

```bash
python -m pytest tests -q
```

You will now see:

- a `START ...` and `END ...` line for every test
- Docker and PostgreSQL fixture lifecycle logs
- schema reset logs before each database-backed test
- per-test step logs describing what payload or graph is being constructed and what behavior is being verified

If you want even more detail for debugging, we can add an optional `DEBUG` mode next.
