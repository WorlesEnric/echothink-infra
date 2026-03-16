from sqlalchemy.dialects.postgresql import ENUM as PGEnum


TASKCENTER_SCHEMA = "taskcenter"

ONTOLOGY_TYPE_ENUM = PGEnum(
    "document",
    "workflow",
    "database_table",
    "database_schema",
    "issue",
    "merge_request",
    "task",
    "task_run",
    "approval",
    "artifact",
    name="ontology_type",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

TASK_STATE_ENUM = PGEnum(
    "draft",
    "ready",
    "scheduled",
    "dispatched",
    "running",
    "blocked",
    "awaiting_human",
    "awaiting_agent",
    "succeeded",
    "failed",
    "cancelled",
    name="task_state",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

SUCCESS_MODE_ENUM = PGEnum(
    "strict",
    "manual_review",
    "best_effort",
    name="success_mode",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

TASK_EDGE_KIND_ENUM = PGEnum(
    "depends_on",
    "blocks",
    "parent_of",
    "spawned",
    "supersedes",
    "related_to",
    name="task_edge_kind",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

ENTITY_EDGE_KIND_ENUM = PGEnum(
    "mentions",
    "reads_from",
    "writes_to",
    "depends_on",
    "derived_from",
    name="entity_edge_kind",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

DISPATCH_TARGET_ENUM = PGEnum(
    "clawcluster",
    "n8n",
    "human",
    "hatchet",
    name="dispatch_target",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

ACTOR_KIND_ENUM = PGEnum(
    "human",
    "agent",
    "service",
    "automation",
    name="actor_kind",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)

ACCEPTANCE_CHECK_TYPE_ENUM = PGEnum(
    "test_command",
    "expected_artifact",
    "publish_target",
    "human_review",
    "best_effort_note",
    name="acceptance_check_type",
    schema=TASKCENTER_SCHEMA,
    create_type=False,
)
