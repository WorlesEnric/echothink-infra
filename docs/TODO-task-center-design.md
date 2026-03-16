# Task Center Design

## 1. Purpose

Task Center is the missing domain coordination plane inside EchoThink Infra.

Its job is to turn scattered human actions, agent actions, and component events into a single durable task model that agents can reason over before they operate on any individual component.

Task Center is not just a task list. It is the place where EchoThink should:

- observe operations across Outline, GitLab, n8n, Dify, Supabase, Hatchet, and ClawCluster;
- let humans and agents discuss work in the context of concrete component elements;
- define standalone and compositional tasks as first-class objects;
- record success indicators, validation plans, and approval requirements;
- schedule executable work through Hatchet;
- project durable temporal memory into Graphiti so agents can query organizational history instead of reconstructing it from chat logs.

## 2. Decision Summary

The recommended design is:

> `Task Center = task and operations ledger + discussion plane + DAG planner + Hatchet dispatcher + Graphiti projector`

The key decisions are:

- Task Center belongs in `echothink-infra`, not `echothink-clawcluster`.
- Supabase/Postgres is the source of truth for Task Center state.
- Graphiti stores derived temporal knowledge, not the only canonical ledger.
- Hatchet remains the durable execution substrate for runnable task DAGs and schedules.
- ClawCluster remains the agent execution plane and consumes dispatches through a dedicated bridge contract.
- n8n remains the easiest normalization layer for external products that do not emit Task Center-ready events directly.

## 3. Why Task Center Lives in EchoThink Infra

Task Center should live with the systems that already own durable collaboration truth:

- Outline owns long-form intent and reviewable documents.
- GitLab owns code truth and merge history.
- Supabase/Postgres owns structured multi-tenant state and realtime fanout.
- Hatchet owns durable workflow execution and scheduling.
- Graphiti owns temporal knowledge projection and queryable cross-component memory.
- n8n owns cross-service automation and adapter workflows.

Task Center sits above those systems and below ClawCluster.

It is upstream of execution because humans and agents use it to decide what work exists, what it relates to, how tasks compose into DAGs, and what “done” means before worker execution starts.

## 4. Topology

```text
                         Internet / Internal Users
                                   |
                                 Nginx
                                   |
                    +----------------------------------+
                    |      Task Center API / UI        |
                    +----------------------------------+
                      |            |            |
                      |            |            |
               Supabase/Postgres  Hatchet    Graphiti Projector
                      |            |            |
                      |            |         Graphiti
                      |
            +-----------------------------+
            | taskcenter schema + realtime|
            +-----------------------------+
                      |
          +-----------+------------+-------------------+
          |           |            |                   |
       Outline      GitLab        n8n              ClawCluster
       adapters     adapters    adapters        task-center bridge
```

In v1, Task Center can ship as one deployable service with several logical modules instead of many microservices.

## 5. What Task Center Owns

Task Center should own the following responsibilities.

### 5.1 Operation ledger

Every meaningful human or agent operation should become a normalized event record with:

- who acted;
- what component the operation touched;
- which concrete element was involved;
- when the action happened;
- which task or tasks it affected;
- where the raw evidence lives.

### 5.2 Task definition and discussion

For every task, Task Center should store:

- natural-language objective;
- linked component elements;
- assigned or requested actor;
- discussion thread between human and agent participants;
- acceptance criteria or explicit “manual review required” mode;
- risk, approval, and scheduling metadata.

### 5.3 Compositional DAGs

Task Center should model compositional work as a DAG of task nodes rather than force everything into one flat work queue.

Each node should support:

- dependency edges;
- independent execution state;
- its own acceptance policy;
- its own worker-family hint;
- its own artifacts and evidence.

### 5.4 Dispatch planning

Task Center decides when a task node is runnable and when it should be dispatched to:

- ClawCluster for agent execution;
- humans for manual execution;
- n8n for deterministic automation;
- a scheduled wake-up through Hatchet.

### 5.5 Temporal graph projection

Task Center projects durable facts and episodes into Graphiti so agents can later answer questions such as:

- which document mentioned this workflow;
- which database change was introduced by which workflow request;
- which task superseded a prior decision;
- which agent attempted a task before and why it failed.

## 6. What Task Center Does Not Own

Task Center should not replace existing runtime systems.

It should not own:

- worker lifecycle or live agent coordination inside ClawCluster;
- Matrix as the execution-room transport;
- source-of-truth documents already stored in Outline or GitLab;
- LLM trace collection already handled by Langfuse;
- durable retry and schedule mechanics already handled by Hatchet.

## 7. Suggested Data Model

The recommended v1 storage model is a dedicated `taskcenter` schema inside the shared Supabase PostgreSQL database.

### 7.1 Core tables

| Table | Purpose |
|------|---------|
| `taskcenter.actors` | Humans, agents, services, and automation identities that perform operations or participate in tasks |
| `taskcenter.entities` | Canonical ontology records that represent the real objects Task Center and Graphiti care about |
| `taskcenter.entity_aliases` | Searchable human-visible names, titles, slugs, paths, schema names, issue numbers, and other shared identifiers |
| `taskcenter.entity_observations` | Source-side observations that connect heterogeneous component fields to canonical entities without maintaining full digital twins |
| `taskcenter.entity_edges` | Stable cross-entity relationships such as `MENTIONS`, `READS_FROM`, `WRITES_TO`, `DEPENDS_ON`, and `DERIVED_FROM` |
| `taskcenter.events` | Immutable normalized operation ledger |
| `taskcenter.event_entities` | Join table linking one event to one or more canonical entities |
| `taskcenter.tasks` | Canonical task records |
| `taskcenter.task_entities` | Join table linking tasks to the entities they discuss, touch, or produce |
| `taskcenter.task_edges` | DAG edges between tasks or task nodes |
| `taskcenter.task_messages` | Human-agent discussion messages, notes, summaries, and decisions |
| `taskcenter.acceptance_specs` | Success indicators, tests, manual review gates, and best-effort completion policies |
| `taskcenter.acceptance_results` | Results of checks, validations, or human review decisions |
| `taskcenter.dispatches` | Requests to execute a task node on a target execution plane |
| `taskcenter.dispatch_attempts` | Individual delivery attempts to ClawCluster, n8n, or other executors |
| `taskcenter.schedules` | Deferred, recurring, or cron-like execution intents |
| `taskcenter.artifacts` | References to artifacts produced or attached at the task-center level |

### 7.2 Entity-first model

Task Center should not maintain a separate history model for every component.

The components are too heterogeneous for that approach to stay maintainable. Instead, Task Center and Graphiti should use an entity ontology model.

That means:

- the canonical object is an `entity`, not a component-local record type;
- a document in Outline, a workflow in n8n, a merge request in GitLab, or a table in Supabase is treated as an entity instance in a shared ontology;
- components are only observation sources for those entities;
- task context is managed through linked entity ids, not through component-specific history trees.

A practical `taskcenter.entities` row should contain at least:

- `id`
- `workspace_id`
- `ontology_type`
- `canonical_name`
- `canonical_summary`
- `status`
- `metadata_json`
- `created_at`
- `updated_at`

Suggested `ontology_type` examples include:

- `document`
- `workflow`
- `database_table`
- `database_schema`
- `issue`
- `merge_request`
- `task`
- `task_run`
- `approval`
- `artifact`

### 7.3 `taskcenter.entity_aliases` and `taskcenter.entity_observations`

Because third-party frontends do not expose Task Center ids or Graphiti ids, the platform must resolve entities by identifiers that are visible in both places: names, titles, slugs, paths, project numbers, schema names, workflow names, and similar fields.

This is why Task Center needs an entity search index.

`taskcenter.entity_aliases` should store normalized lookup values such as:

- Outline document title, slug, collection path, URL path
- GitLab issue title, project path, issue IID, MR IID
- n8n workflow name, folder path, public or internal URL
- Dify workflow name or app name
- Supabase schema name, table name, fully-qualified `schema.table`
- Hatchet workflow name, run id, schedule name

`taskcenter.entity_observations` should store source-side sightings of those entities with fields such as:

- `entity_id`
- `source_component`
- `source_object_type`
- `source_native_id` when server-side events provide one
- `observed_name`
- `locator_json` for paths, slugs, URLs, or compound identifiers
- `raw_ref`
- `observed_at`
- `confidence`
- `fingerprint`

The important rule is that components sync observations, not full digital twins.

### 7.4 Entity resolution and search

Every sync path should emit an observation envelope. Task Center then resolves that observation to an existing entity or creates a new one.

The resolution order should be:

1. exact match on stable external identifier;
2. exact match on a compound identifier such as `project + iid` or `schema + table`;
3. normalized alias match within the same workspace and ontology type;
4. fuzzy candidate search across `entity_aliases` and recent `entity_observations`;
5. explicit human or agent confirmation if multiple high-confidence candidates remain;
6. new entity creation if no candidate passes the threshold.

The search engine for Task Center should index at least:

- `entities.canonical_name`
- `entity_aliases.alias_value`
- `entity_aliases.alias_type`
- `entity_observations.observed_name`
- selected locator fields such as path, slug, URL path, `schema.table`, `project/iid`

This allows a user to search by the visible name of a document or workflow even though the component frontend never exposes the canonical entity id.

### 7.5 `taskcenter.tasks`

Tasks should be semantic work objects, not just queue items.

Recommended fields:

- `id`
- `workspace_id`
- `parent_task_id` for nested decomposition when helpful
- `title`
- `objective`
- `task_type`
- `state`
- `priority`
- `risk_level`
- `requested_by_actor_id`
- `assigned_to_actor_id` or `assigned_execution_family`
- `success_mode`
- `approval_policy`
- `due_at`
- `schedule_policy_json`
- `context_json`

Suggested `success_mode` values:

- `strict` — explicit checks must pass
- `manual_review` — work requires human judgment to close
- `best_effort` — acceptable when a precise test is impractical

Suggested task states:

- `draft`
- `ready`
- `scheduled`
- `dispatched`
- `running`
- `blocked`
- `awaiting_human`
- `awaiting_agent`
- `succeeded`
- `failed`
- `cancelled`

### 7.6 `taskcenter.task_edges`

`task_edges` is the basis for compositional DAG execution.

Recommended edge kinds:

- `depends_on`
- `blocks`
- `parent_of`
- `spawned`
- `supersedes`
- `related_to`

Hatchet should execute runnable DAG nodes, but Task Center remains the place that defines the DAG and knows why those edges exist.

### 7.7 `taskcenter.task_messages`

This table is the human-agent collaboration surface.

Not every low-level Matrix message needs to live here. Instead, this table should hold structured task discussion such as:

- human task requests;
- agent clarifying questions;
- approval decisions;
- summarized execution updates;
- final result reviews.

### 7.8 `taskcenter.acceptance_specs`

Acceptance must be first-class.

Each task should be able to declare one or more checks such as:

- test command or workflow;
- expected artifact;
- expected publish target;
- human review checklist;
- best-effort note.

This is where the “always succeed because verification is non-trivial” case should be modeled explicitly rather than implied.

## 8. Event Ingestion Model

Task Center should ingest observations and domain events, not try to mirror every component as a custom digital twin.

### 8.1 Observation envelope

Every adapter should normalize incoming data into the same observation envelope before resolution.

Recommended fields are:

- `source_component`
- `source_object_type`
- `event_type`
- `workspace_id`
- `actor_ref`
- `source_native_id` when available
- `display_name`
- `secondary_identifiers_json`
- `deep_link`
- `payload_json`
- `raw_ref`
- `observed_at`

This envelope is intentionally small. It captures what was observed and how a human or agent would later recognize the same thing again.

### 8.2 Direct adapters

Use direct adapters when the upstream system already exposes a reliable webhook or callback contract.

Likely direct sources:

- Outline webhooks
- GitLab webhooks
- Hatchet workflow callbacks
- ClawCluster bridge callbacks

### 8.3 n8n-mediated adapters

Use n8n when upstream products need transformation, polling, signature normalization, fanout, or enrichment before the event is useful.

Likely n8n-mediated sources:

- Dify events
- some n8n-internal workflow outputs
- database or external SaaS event shaping

### 8.4 Resolver pipeline

The sync path into Task Center and Graphiti should be:

1. an adapter emits a normalized observation envelope;
2. Task Center appends the immutable raw event into `taskcenter.events`;
3. the entity resolver matches or creates the canonical entity record;
4. the resolver writes `entity_aliases` and `entity_observations` updates;
5. Task Center links the event to one or more entities in `event_entities`;
6. Task Center links the relevant task to those entities in `task_entities` when applicable;
7. a projection job turns the resolved entity event into Graphiti episodes and temporal edges.

This keeps the component sync logic small while giving Graphiti a consistent entity-centric memory stream.

### 8.5 Internal events

Task Center should also emit its own internal events when a task is created, linked, rescheduled, approved, decomposed, or completed.

These internal events matter because Graphiti needs to observe not only component changes but also the reasoning and coordination steps that led to them.

### 8.6 Search-driven user attachment flow

Because component frontends do not expose canonical entity ids, the normal user flow should be:

1. the user opens Task Center and searches by a visible field such as document title, workflow name, issue number, or `schema.table`;
2. Task Center returns entity candidates from the alias and observation index;
3. the user or agent selects the intended entity;
4. Task Center stores the task-to-entity link by canonical `entity_id`.

This makes the task model entity-first even when the source UIs are not.


## 9. Graphiti Projection Model

Graphiti should be entity-ontology modeled.

It should not mirror a separate per-component history tree. Instead, the graph should maintain temporal history around canonical entities and their relationships, regardless of which component produced the observation.

### 9.1 Projection principles

The projection rules should be:

1. every real object of interest resolves to one canonical entity identity;
2. component events become episodes attached to those canonical entities;
3. aliases, slugs, paths, issue numbers, and similar identifiers remain lookup metadata rather than becoming the primary graph identity;
4. stable entity-to-entity relations become graph edges;
5. superseded facts and relations are invalidated temporally rather than overwritten;
6. raw evidence remains in Postgres and MinIO, while Graphiti stores the temporal semantic layer.

### 9.2 Suggested graph nodes

- `Actor`
- `Entity`
- `Task`
- `TaskRun`
- `Approval`
- `Artifact`
- `Episode`

`Entity` should carry an ontology class or label such as:

- `Document`
- `Workflow`
- `DatabaseTable`
- `Issue`
- `MergeRequest`
- `Schema`

### 9.3 Suggested graph relations

- `MENTIONS`
- `READS_FROM`
- `WRITES_TO`
- `DEPENDS_ON`
- `BLOCKS`
- `ASSIGNED_TO`
- `EXECUTED_BY`
- `PRODUCED`
- `DERIVED_FROM`
- `SUPERSEDES`
- `APPROVED_BY`

### 9.4 Sync -> Graphiti pipeline

The projection pipeline should be:

1. adapter or callback emits an observation;
2. Task Center persists the raw event and resolves the canonical entity;
3. Task Center writes or updates aliases and entity observations;
4. Task Center emits a projector job keyed by `entity_id` and `event_id`;
5. the projector writes a Graphiti episode summarizing the observed change;
6. the projector updates or invalidates entity edges as required;
7. the projector records the Graphiti episode reference back in Task Center for traceability.

This gives the system history by entity rather than by component clone.

### 9.5 Temporal fields

The projection should preserve at least:

- `observed_at`
- `valid_at`
- `invalid_at`
- `ingested_at`

That gives agents both current context and historical path dependence.

## 10. Hatchet Integration

Hatchet should not become the semantic task center. It should remain the durable execution engine.

Task Center uses Hatchet in four main ways.

### 10.1 Single-node dispatch

For a runnable task node, Hatchet executes a workflow that:

1. acquires the dispatch lease;
2. calls the ClawCluster task-center bridge;
3. waits for completion, cancellation, or timeout;
4. records result state back in Task Center.

### 10.2 DAG execution

For a compositional task, Hatchet walks the dependency graph and dispatches nodes whose predecessors have satisfied their acceptance conditions.

### 10.3 Scheduled work

For delayed, recurring, or wake-up tasks, Hatchet is the scheduler of record.

### 10.4 Maintenance and reconciliation

Hatchet runs reconciliation workflows to:

- retry undelivered callbacks;
- resync dispatch state from ClawCluster;
- wake tasks waiting on deadlines or approvals.

### 10.5 Queue model

Task Center should expose execution family hints that Hatchet and ClawCluster can both understand:

- `planner`
- `workflow`
- `coding`
- `qa`
- `knowledge`

Hatchet owns durable queueing. ClawCluster owns live worker assignment inside each family.

## 11. Interaction with ClawCluster

Task Center should not submit raw component events straight to workers.

Instead, it should dispatch canonical task nodes to a dedicated ClawCluster bridge using payloads that include:

- Task Center task id
- optional task node id
- dispatch id
- workspace id
- objective and summary
- linked entities and display aliases
- acceptance specs
- risk and approval metadata
- artifact and spec locations
- preferred execution family

ClawCluster then translates that request into runtime-native `work_items`, `task_runs`, Matrix rooms, artifacts, approval events, and completion events.

The detailed runtime contract belongs in `echothink-clawcluster/docs/integrations/task-center-bridge.md`.

## 12. Example Flow

Consider the case you described: a human defines a task that links an Outline document, an n8n workflow, and a Supabase table.

1. Outline update, workflow metadata, and database context are normalized into entity observations and resolved into canonical `entities`.
2. The human opens Task Center, searches by visible names or identifiers, and creates a task linked to those entities.
3. Task Center records the request, discussion, and acceptance specs.
4. An agent or human decomposes the task into a DAG of sub-tasks.
5. Runnable nodes are scheduled through Hatchet.
6. Hatchet dispatches an executable node to the ClawCluster task-center bridge.
7. ClawCluster creates the corresponding `work_item`, Matrix room, and `task_run` lifecycle.
8. Execution evidence, approvals, artifacts, and completion flow back into Task Center.
9. Task Center projects the stable memory into Graphiti.
10. A later agent can query Graphiti and Task Center to understand what changed, why it changed, and which related components were involved.

## 13. V1 Implementation Order

The smallest useful v1 is:

1. add `taskcenter` schema and normalized event/task tables;
2. ship Task Center API for task creation, linking, discussion, and acceptance specs;
3. ingest Outline, GitLab, and ClawCluster bridge events;
4. dispatch runnable tasks through Hatchet;
5. implement entity resolution, search indexing, and Graphiti projection from normalized task and event records;
6. add richer schedulers, DAG authoring UX, and broader component adapters afterward.

## 14. Final Boundary

The clean boundary is:

- `echothink-infra` owns the canonical task and operations model;
- `echothink-clawcluster` owns supervised agent execution against that model;
- Graphiti gives agents temporal memory about both component history and task history;
- Hatchet gives the platform durable execution, scheduling, and retry semantics.

That split keeps Task Center where cross-component truth belongs, while keeping ClawCluster focused on runtime coordination rather than becoming a second collaboration database.
