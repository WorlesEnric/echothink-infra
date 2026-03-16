import type { ActorKind } from "@/lib/types/enums"

export interface ActorCreate {
  workspace_id: string
  actor_kind: ActorKind
  external_id?: string | null
  display_name: string
  email?: string | null
  metadata_json?: Record<string, unknown>
}

export interface ActorUpdate {
  workspace_id?: string | null
  actor_kind?: ActorKind | null
  external_id?: string | null
  display_name?: string | null
  email?: string | null
  metadata_json?: Record<string, unknown> | null
}

export interface ActorResponse {
  id: string
  workspace_id: string
  actor_kind: ActorKind
  external_id: string | null
  display_name: string
  email: string | null
  metadata_json: Record<string, unknown>
  created_at: string
  updated_at: string
}
