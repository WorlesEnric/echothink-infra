import { apiFetch } from "@/lib/api/client"
import type {
  EntityAliasCreate,
  EntityAliasResponse,
  EntityCreate,
  EntityDetailResponse,
  EntityResponse,
  EntitySearchRequest,
  EntitySearchResult,
  EntityUpdate,
} from "@/lib/types/entities"

export function listEntities(workspaceId: string, ontologyType?: string): Promise<EntityResponse[]> {
  return apiFetch<EntityResponse[]>("/entities", {
    method: "GET",
    params: {
      workspace_id: workspaceId,
      ontology_type: ontologyType,
    },
  })
}

export function getEntity(entityId: string): Promise<EntityDetailResponse> {
  return apiFetch<EntityDetailResponse>(`/entities/${entityId}`, {
    method: "GET",
  })
}

export function createEntity(data: EntityCreate): Promise<EntityResponse> {
  return apiFetch<EntityResponse>("/entities", {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function updateEntity(entityId: string, data: EntityUpdate): Promise<EntityResponse> {
  return apiFetch<EntityResponse>(`/entities/${entityId}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  })
}

export function addAlias(entityId: string, data: EntityAliasCreate): Promise<EntityAliasResponse> {
  return apiFetch<EntityAliasResponse>(`/entities/${entityId}/aliases`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function searchEntities(data: EntitySearchRequest): Promise<EntitySearchResult[]> {
  return apiFetch<EntitySearchResult[]>("/entities/search", {
    method: "POST",
    body: JSON.stringify(data),
  })
}
