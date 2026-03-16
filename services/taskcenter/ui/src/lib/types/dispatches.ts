import type { DispatchTarget } from "@/lib/types/enums"

export interface DispatchCreate {
  task_id: string
  workspace_id: string
  target: DispatchTarget
  execution_family?: string | null
  payload_json?: Record<string, unknown>
  state?: string
}

export interface DispatchUpdate {
  state?: string | null
  execution_family?: string | null
  payload_json?: Record<string, unknown> | null
}

export interface DispatchResponse {
  id: string
  task_id: string
  workspace_id: string
  target: DispatchTarget
  execution_family: string | null
  payload_json: Record<string, unknown>
  state: string
  created_at: string
  updated_at: string
}

export interface DispatchAttemptCreate {
  attempt_number?: number
  status: string
  response_json?: Record<string, unknown>
  started_at?: string | null
  completed_at?: string | null
  error_message?: string | null
}

export interface DispatchAttemptResponse {
  id: string
  dispatch_id: string
  attempt_number: number
  status: string
  response_json: Record<string, unknown>
  started_at: string
  completed_at: string | null
  error_message: string | null
}

export interface DispatchDetailResponse {
  dispatch: DispatchResponse
  attempts: DispatchAttemptResponse[]
}

export interface ScheduleCreate {
  task_id?: string | null
  workspace_id: string
  schedule_type: string
  cron_expression?: string | null
  next_run_at?: string | null
  last_run_at?: string | null
  enabled?: boolean
  config_json?: Record<string, unknown>
}

export interface ScheduleResponse {
  id: string
  task_id: string | null
  workspace_id: string
  schedule_type: string
  cron_expression: string | null
  next_run_at: string | null
  last_run_at: string | null
  enabled: boolean
  config_json: Record<string, unknown>
  created_at: string
  updated_at: string
}
