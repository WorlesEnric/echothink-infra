import type {
  AcceptanceCheckType,
  SuccessMode,
  TaskEdgeKind,
  TaskState,
} from "@/lib/types/enums"

export interface TaskCreate {
  workspace_id: string
  parent_task_id?: string | null
  title: string
  objective?: string | null
  task_type?: string | null
  state?: TaskState
  priority?: number
  risk_level?: string | null
  requested_by_actor_id?: string | null
  assigned_to_actor_id?: string | null
  assigned_execution_family?: string | null
  success_mode?: SuccessMode
  approval_policy?: string | null
  due_at?: string | null
  schedule_policy_json?: Record<string, unknown>
  context_json?: Record<string, unknown>
}

export interface TaskUpdate {
  workspace_id?: string | null
  parent_task_id?: string | null
  title?: string | null
  objective?: string | null
  task_type?: string | null
  state?: TaskState | null
  priority?: number | null
  risk_level?: string | null
  requested_by_actor_id?: string | null
  assigned_to_actor_id?: string | null
  assigned_execution_family?: string | null
  success_mode?: SuccessMode | null
  approval_policy?: string | null
  due_at?: string | null
  schedule_policy_json?: Record<string, unknown> | null
  context_json?: Record<string, unknown> | null
}

export interface TaskResponse {
  id: string
  workspace_id: string
  parent_task_id: string | null
  title: string
  objective: string | null
  task_type: string | null
  state: TaskState
  priority: number
  risk_level: string | null
  requested_by_actor_id: string | null
  assigned_to_actor_id: string | null
  assigned_execution_family: string | null
  success_mode: SuccessMode
  approval_policy: string | null
  due_at: string | null
  schedule_policy_json: Record<string, unknown>
  context_json: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface TaskEntityLinkCreate {
  entity_id: string
  relationship?: string
}

export interface TaskEntityLinkResponse {
  id: string
  task_id: string
  entity_id: string
  relationship: string
}

export interface TaskEdgeCreate {
  target_task_id: string
  edge_kind: TaskEdgeKind
  metadata_json?: Record<string, unknown>
}

export interface TaskEdgeResponse {
  id: string
  workspace_id: string
  source_task_id: string
  target_task_id: string
  edge_kind: TaskEdgeKind
  metadata_json: Record<string, unknown>
  created_at: string
}

export interface TaskMessageCreate {
  actor_id?: string | null
  message_type: string
  content: string
  metadata_json?: Record<string, unknown>
}

export interface TaskMessageResponse {
  id: string
  task_id: string
  actor_id: string | null
  message_type: string
  content: string
  metadata_json: Record<string, unknown>
  created_at: string
}

export interface AcceptanceSpecCreate {
  check_type: AcceptanceCheckType
  check_name: string
  check_config_json?: Record<string, unknown>
  required?: boolean
  ordinal?: number
}

export interface AcceptanceSpecResponse {
  id: string
  task_id: string
  check_type: AcceptanceCheckType
  check_name: string
  check_config_json: Record<string, unknown>
  required: boolean
  ordinal: number
  created_at: string
}

export interface AcceptanceResultCreate {
  spec_id: string
  passed?: boolean | null
  result_data_json?: Record<string, unknown>
  evaluated_by_actor_id?: string | null
}

export interface AcceptanceResultResponse {
  id: string
  spec_id: string
  task_id: string
  passed: boolean | null
  result_data_json: Record<string, unknown>
  evaluated_by_actor_id: string | null
  evaluated_at: string
}

export interface TaskDetailResponse {
  task: TaskResponse
  entities: TaskEntityLinkResponse[]
  edges: TaskEdgeResponse[]
  messages: TaskMessageResponse[]
}

export interface TaskDagResponse {
  root_task_id: string
  nodes: TaskResponse[]
  edges: TaskEdgeResponse[]
}
