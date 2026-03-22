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

`workflow/` now holds cross-service flows that stitch the live components together, and `e2e/` can later layer browser and operator journeys on top.

## Current Scope

This repo now implements the reusable Python/Docker test base plus these concrete packs:

- `contract/pkg00_postgres_contract`
- `contract/pkg01_stateful_store_contract`
- `component/pkg02_supabase_component`
- `component/pkg03_litellm_component`
- `component/pkg04_dify_component`
- `component/pkg05_hatchet_component`
- `component/pkg06_graphiti_component`
- `component/pkg07_langfuse_component`
- `component/pkg08_n8n_component`
- `component/pkg09_outline_component`
- `component/pkg10_gitlab_component`
- `component/pkg11_taskcenter_component`
- `workflow/pkg00_cross_service_workflow`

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
python -m pytest tests/workflow
python -m pytest
```

Run only the live black-box component probes:

```bash
python -m pytest tests/component -m blackbox -q
```

Run the unified live infra/runtime slice:

```bash
python -m pytest -m infra -q
```

Run only the cross-service workflow pack:

```bash
python -m pytest tests/workflow
make test-workflow
```

Run the current end-to-end slice:

```bash
python -m pytest -m e2e -q
make test-e2e
```

This E2E entry currently covers:

- real GitLab issue creation
- GitLab webhook delivery into Task Center
- Task Center runtime intake and Hatchet-backed Outline publication
- Outline document materialization and verification
- Outline event re-ingest back into Task Center
- Task Center to Graphiti projection verification
- Task Center ready task dispatch through Hatchet into the live `clawcluster-bridge`
- `clawcluster` callback closure back into Task Center dispatch/task/event state

This is the current end-to-end business journey pack. A dedicated `tests/e2e/` tree can still be added later if we want browser journeys or multiple operator-facing scenarios separated from `workflow/`.

Run the focused live acceptance slice for the currently prioritized packs:

```bash
python -m pytest -m infra_focus -q
make test-infra-focus
```

Run the Clawcluster bridge-contract slice:

```bash
python -m pytest -m clawcluster -q
make test-clawcluster
```

This Clawcluster entry currently covers:

- dispatch planning into `clawcluster`
- dispatch execution acknowledgement for `clawcluster`
- webhook callback closure for `clawcluster`
- Hatchet transport for pending `clawcluster` dispatches
- Hatchet failure reconciliation back onto `clawcluster` dispatch/task state
- live `Task Center -> Hatchet -> clawcluster-bridge -> callback` black-box verification

This does not yet cover a real Clawcluster service runtime. The current live slice uses the bridge harness in
`tests/scripts/clawcluster_bridge.py` to verify the EchoThink-side contract.

This focused entry currently covers:

- Supabase
- LiteLLM
- Graphiti
- n8n
- Outline
- Task Center x GitLab live webhook

This marker now covers the currently verified live black-box packs for:

- PostgreSQL
- Redis
- MinIO
- Nginx
- Hatchet
- Outline authenticated CRUD and revision restore
- Task Center live API wired through Hatchet into Outline

These tests require a running Docker daemon because PostgreSQL is provisioned through `testcontainers`.

The black-box packs also require Docker Compose because they bring up and probe the live infra services from the local stack.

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
