import type { EntityResponse } from "@/lib/types/entities"

export interface ObservationEnvelope {
  source_component: string
  source_object_type: string
  event_type: string
  workspace_id: string
  actor_ref?: string | null
  source_native_id?: string | null
  display_name?: string | null
  secondary_identifiers_json?: Record<string, unknown>
  deep_link?: string | null
  payload_json?: Record<string, unknown>
  raw_ref?: string | null
  observed_at: string
}

export interface EventResponse {
  id: string
  workspace_id: string
  source_component: string
  source_object_type: string
  event_type: string
  actor_id: string | null
  actor_ref: string | null
  source_native_id: string | null
  display_name: string | null
  deep_link: string | null
  payload_json: Record<string, unknown>
  raw_ref: string | null
  observed_at: string
  ingested_at: string
}

export interface EventLinkedEntityResponse {
  entity: EntityResponse
  role: string
}

export interface EventDetailResponse {
  event: EventResponse
  entities: EventLinkedEntityResponse[]
}
