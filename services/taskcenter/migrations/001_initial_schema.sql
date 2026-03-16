SET search_path = taskcenter, public;

-- Task Center initial schema.
--
-- This migration assumes the `taskcenter` database already exists and that the
-- `uuid-ossp` and `pg_trgm` extensions have been enabled by the PostgreSQL init
-- scripts before it is applied.

CREATE SCHEMA IF NOT EXISTS taskcenter;

-- Stable enums used by the canonical task, entity, and dispatch models.
-- PostgreSQL versions commonly used in infrastructure stacks do not support
-- `CREATE TYPE IF NOT EXISTS`, so each enum is created through an idempotent DO
-- block scoped to the `taskcenter` schema.

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'ontology_type'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.ontology_type AS ENUM (
      'document',
      'workflow',
      'database_table',
      'database_schema',
      'issue',
      'merge_request',
      'task',
      'task_run',
      'approval',
      'artifact'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'task_state'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.task_state AS ENUM (
      'draft',
      'ready',
      'scheduled',
      'dispatched',
      'running',
      'blocked',
      'awaiting_human',
      'awaiting_agent',
      'succeeded',
      'failed',
      'cancelled'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'success_mode'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.success_mode AS ENUM (
      'strict',
      'manual_review',
      'best_effort'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'task_edge_kind'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.task_edge_kind AS ENUM (
      'depends_on',
      'blocks',
      'parent_of',
      'spawned',
      'supersedes',
      'related_to'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'entity_edge_kind'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.entity_edge_kind AS ENUM (
      'mentions',
      'reads_from',
      'writes_to',
      'depends_on',
      'derived_from'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'dispatch_target'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.dispatch_target AS ENUM (
      'clawcluster',
      'n8n',
      'human',
      'hatchet'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'actor_kind'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.actor_kind AS ENUM (
      'human',
      'agent',
      'service',
      'automation'
    );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type AS type_def
    JOIN pg_namespace AS namespace_def ON namespace_def.oid = type_def.typnamespace
    WHERE type_def.typname = 'acceptance_check_type'
      AND namespace_def.nspname = 'taskcenter'
  ) THEN
    CREATE TYPE taskcenter.acceptance_check_type AS ENUM (
      'test_command',
      'expected_artifact',
      'publish_target',
      'human_review',
      'best_effort_note'
    );
  END IF;
END $$;

-- Identity records for humans, agents, services, and automations.
CREATE TABLE IF NOT EXISTS actors (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  actor_kind actor_kind NOT NULL,
  external_id TEXT,
  display_name TEXT NOT NULL,
  email TEXT,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT actors_workspace_id_external_id_key UNIQUE (workspace_id, external_id)
);

-- Canonical ontology entities shared across Task Center and adjacent services.
CREATE TABLE IF NOT EXISTS entities (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  ontology_type ontology_type NOT NULL,
  canonical_name TEXT NOT NULL,
  canonical_summary TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Searchable aliases that let external systems resolve visible names to entities.
CREATE TABLE IF NOT EXISTS entity_aliases (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  alias_type TEXT NOT NULL,
  alias_value TEXT NOT NULL,
  source_component TEXT,
  is_primary BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Raw source-side observations used during entity resolution and reconciliation.
CREATE TABLE IF NOT EXISTS entity_observations (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  source_component TEXT NOT NULL,
  source_object_type TEXT NOT NULL,
  source_native_id TEXT,
  observed_name TEXT NOT NULL,
  locator_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  raw_ref TEXT,
  observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  confidence REAL NOT NULL DEFAULT 1.0,
  fingerprint TEXT
);

-- Time-aware relationships between canonical entities.
CREATE TABLE IF NOT EXISTS entity_edges (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  source_entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  target_entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  edge_kind entity_edge_kind NOT NULL,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  valid_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  invalid_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Immutable normalized event ledger for cross-system activity ingestion.
CREATE TABLE IF NOT EXISTS events (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  source_component TEXT NOT NULL,
  source_object_type TEXT NOT NULL,
  event_type TEXT NOT NULL,
  actor_id UUID REFERENCES actors(id),
  actor_ref TEXT,
  source_native_id TEXT,
  display_name TEXT,
  deep_link TEXT,
  payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  raw_ref TEXT,
  observed_at TIMESTAMPTZ NOT NULL,
  ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Join table that links normalized events to the canonical entities they touch.
CREATE TABLE IF NOT EXISTS event_entities (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_id UUID NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'related',
  CONSTRAINT event_entities_event_id_entity_id_key UNIQUE (event_id, entity_id)
);

-- Canonical task records, including hierarchy, assignment, and success policy.
CREATE TABLE IF NOT EXISTS tasks (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  parent_task_id UUID REFERENCES tasks(id),
  title TEXT NOT NULL,
  objective TEXT,
  task_type TEXT,
  state task_state NOT NULL DEFAULT 'draft',
  priority INTEGER NOT NULL DEFAULT 0,
  risk_level TEXT,
  requested_by_actor_id UUID REFERENCES actors(id),
  assigned_to_actor_id UUID REFERENCES actors(id),
  assigned_execution_family TEXT,
  success_mode success_mode NOT NULL DEFAULT 'best_effort',
  approval_policy TEXT,
  due_at TIMESTAMPTZ,
  schedule_policy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Join table between tasks and the entities they reference, change, or produce.
CREATE TABLE IF NOT EXISTS task_entities (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  entity_id UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  relationship TEXT NOT NULL DEFAULT 'related',
  CONSTRAINT task_entities_task_id_entity_id_key UNIQUE (task_id, entity_id)
);

-- Directed edges between tasks for dependency and lineage tracking.
CREATE TABLE IF NOT EXISTS task_edges (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  workspace_id UUID NOT NULL,
  source_task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  target_task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  edge_kind task_edge_kind NOT NULL,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT task_edges_source_task_id_target_task_id_edge_kind_key UNIQUE (
    source_task_id,
    target_task_id,
    edge_kind
  )
);

-- Human-agent collaboration messages, summaries, and decision notes.
CREATE TABLE IF NOT EXISTS task_messages (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  actor_id UUID REFERENCES actors(id),
  message_type TEXT NOT NULL,
  content TEXT NOT NULL,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Declarative acceptance criteria for tasks.
CREATE TABLE IF NOT EXISTS acceptance_specs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  check_type acceptance_check_type NOT NULL,
  check_name TEXT NOT NULL,
  check_config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  required BOOLEAN NOT NULL DEFAULT true,
  ordinal INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Results captured from automated checks or human review.
CREATE TABLE IF NOT EXISTS acceptance_results (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  spec_id UUID NOT NULL REFERENCES acceptance_specs(id) ON DELETE CASCADE,
  task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  passed BOOLEAN,
  result_data_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  evaluated_by_actor_id UUID REFERENCES actors(id),
  evaluated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Dispatch intents that hand tasks to execution planes such as Hatchet or n8n.
CREATE TABLE IF NOT EXISTS dispatches (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  workspace_id UUID NOT NULL,
  target dispatch_target NOT NULL,
  execution_family TEXT,
  payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  state TEXT NOT NULL DEFAULT 'pending',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Individual delivery attempts and responses for each dispatch.
CREATE TABLE IF NOT EXISTS dispatch_attempts (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  dispatch_id UUID NOT NULL REFERENCES dispatches(id) ON DELETE CASCADE,
  attempt_number INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL,
  response_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  error_message TEXT
);

-- Deferred or recurring task execution schedules.
CREATE TABLE IF NOT EXISTS schedules (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID REFERENCES tasks(id) ON DELETE SET NULL,
  workspace_id UUID NOT NULL,
  schedule_type TEXT NOT NULL,
  cron_expression TEXT,
  next_run_at TIMESTAMPTZ,
  last_run_at TIMESTAMPTZ,
  enabled BOOLEAN NOT NULL DEFAULT true,
  config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Artifact references for outputs and attachments associated with tasks.
CREATE TABLE IF NOT EXISTS artifacts (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  task_id UUID REFERENCES tasks(id) ON DELETE SET NULL,
  workspace_id UUID NOT NULL,
  artifact_type TEXT NOT NULL,
  name TEXT NOT NULL,
  storage_uri TEXT NOT NULL,
  content_type TEXT,
  size_bytes BIGINT,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Ensure only one active edge of a given kind exists between the same entities.
CREATE UNIQUE INDEX IF NOT EXISTS entity_edges_active_unique_idx
  ON entity_edges (source_entity_id, target_entity_id, edge_kind)
  WHERE invalid_at IS NULL;

-- Fuzzy lookup indexes for entity resolution by visible names and aliases.
CREATE INDEX IF NOT EXISTS entity_aliases_alias_value_trgm_idx
  ON entity_aliases USING GIN (alias_value gin_trgm_ops);

CREATE INDEX IF NOT EXISTS entity_observations_observed_name_trgm_idx
  ON entity_observations USING GIN (observed_name gin_trgm_ops);

CREATE INDEX IF NOT EXISTS entities_canonical_name_trgm_idx
  ON entities USING GIN (canonical_name gin_trgm_ops);

-- Operational indexes for common filters, joins, and scheduler scans.
CREATE INDEX IF NOT EXISTS entities_workspace_id_ontology_type_idx
  ON entities (workspace_id, ontology_type);

CREATE INDEX IF NOT EXISTS entity_aliases_entity_id_idx
  ON entity_aliases (entity_id);

CREATE INDEX IF NOT EXISTS entity_observations_entity_id_idx
  ON entity_observations (entity_id);

CREATE INDEX IF NOT EXISTS entity_observations_source_component_source_native_id_idx
  ON entity_observations (source_component, source_native_id);

CREATE INDEX IF NOT EXISTS events_workspace_id_observed_at_idx
  ON events (workspace_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS events_source_component_source_native_id_idx
  ON events (source_component, source_native_id);

CREATE INDEX IF NOT EXISTS tasks_workspace_id_state_idx
  ON tasks (workspace_id, state);

CREATE INDEX IF NOT EXISTS tasks_parent_task_id_idx
  ON tasks (parent_task_id);

CREATE INDEX IF NOT EXISTS task_messages_task_id_created_at_idx
  ON task_messages (task_id, created_at);

CREATE INDEX IF NOT EXISTS dispatches_task_id_idx
  ON dispatches (task_id);

CREATE INDEX IF NOT EXISTS dispatches_state_idx
  ON dispatches (state);

CREATE INDEX IF NOT EXISTS schedules_next_run_at_enabled_idx
  ON schedules (next_run_at)
  WHERE enabled = true;
