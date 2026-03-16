export const TASK_STATES = [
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
] as const

export type TaskState = (typeof TASK_STATES)[number]

export const SUCCESS_MODES = ["strict", "manual_review", "best_effort"] as const

export type SuccessMode = (typeof SUCCESS_MODES)[number]

export const ONTOLOGY_TYPES = [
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
] as const

export type OntologyType = (typeof ONTOLOGY_TYPES)[number]

export const TASK_EDGE_KINDS = [
  "depends_on",
  "blocks",
  "parent_of",
  "spawned",
  "supersedes",
  "related_to",
] as const

export type TaskEdgeKind = (typeof TASK_EDGE_KINDS)[number]

export const ENTITY_EDGE_KINDS = [
  "mentions",
  "reads_from",
  "writes_to",
  "depends_on",
  "derived_from",
] as const

export type EntityEdgeKind = (typeof ENTITY_EDGE_KINDS)[number]

export const DISPATCH_TARGETS = ["clawcluster", "n8n", "human", "hatchet"] as const

export type DispatchTarget = (typeof DISPATCH_TARGETS)[number]

export const ACTOR_KINDS = ["human", "agent", "service", "automation"] as const

export type ActorKind = (typeof ACTOR_KINDS)[number]

export const ACCEPTANCE_CHECK_TYPES = [
  "test_command",
  "expected_artifact",
  "publish_target",
  "human_review",
  "best_effort_note",
] as const

export type AcceptanceCheckType = (typeof ACCEPTANCE_CHECK_TYPES)[number]

export const TASK_STATE_LABELS: Record<TaskState, string> = {
  draft: "Draft",
  ready: "Ready",
  scheduled: "Scheduled",
  dispatched: "Dispatched",
  running: "Running",
  blocked: "Blocked",
  awaiting_human: "Awaiting Human",
  awaiting_agent: "Awaiting Agent",
  succeeded: "Succeeded",
  failed: "Failed",
  cancelled: "Cancelled",
}

export const ONTOLOGY_TYPE_LABELS: Record<OntologyType, string> = {
  document: "Document",
  workflow: "Workflow",
  database_table: "Database Table",
  database_schema: "Database Schema",
  issue: "Issue",
  merge_request: "Merge Request",
  task: "Task",
  task_run: "Task Run",
  approval: "Approval",
  artifact: "Artifact",
}

export const TASK_STATE_COLORS: Record<TaskState, string> = {
  draft: "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-300",
  ready: "bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-300",
  scheduled: "bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-300",
  dispatched: "bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-300",
  running: "bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-300",
  blocked: "bg-orange-100 text-orange-800 dark:bg-orange-900 dark:text-orange-300",
  awaiting_human: "bg-pink-100 text-pink-800 dark:bg-pink-900 dark:text-pink-300",
  awaiting_agent: "bg-violet-100 text-violet-800 dark:bg-violet-900 dark:text-violet-300",
  succeeded: "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-300",
  failed: "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-300",
  cancelled: "bg-gray-100 text-gray-500 dark:bg-gray-900 dark:text-gray-400",
}
