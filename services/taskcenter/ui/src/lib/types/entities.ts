import type { OntologyType } from "@/lib/types/enums"

export interface EntityCreate {
  workspace_id: string
  ontology_type: OntologyType
  canonical_name: string
  canonical_summary?: string | null
  status?: string
  metadata_json?: Record<string, unknown>
}

export interface EntityUpdate {
  workspace_id?: string | null
  ontology_type?: OntologyType | null
  canonical_name?: string | null
  canonical_summary?: string | null
  status?: string | null
  metadata_json?: Record<string, unknown> | null
}

export interface EntityResponse {
  id: string
  workspace_id: string
  ontology_type: OntologyType
  canonical_name: string
  canonical_summary: string | null
  status: string
  metadata_json: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface EntityAliasCreate {
  alias_type: string
  alias_value: string
  source_component?: string | null
  is_primary?: boolean
}

export interface EntityAliasResponse {
  id: string
  entity_id: string
  alias_type: string
  alias_value: string
  source_component: string | null
  is_primary: boolean
  created_at: string
}

export interface EntityDetailResponse {
  entity: EntityResponse
  aliases: EntityAliasResponse[]
}

export interface EntitySearchRequest {
  query: string
  workspace_id: string
  ontology_type?: OntologyType | null
  limit?: number
}

export interface EntitySearchResult {
  entity: EntityResponse
  score: number
  matched_field: string
}
