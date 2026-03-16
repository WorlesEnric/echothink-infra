import { apiFetch } from "@/lib/api/client"
import type { ActorCreate, ActorResponse, ActorUpdate } from "@/lib/types/actors"

export function listActors(workspaceId: string): Promise<ActorResponse[]> {
  return apiFetch<ActorResponse[]>("/actors", {
    method: "GET",
    params: {
      workspace_id: workspaceId,
    },
  })
}

export function getActor(actorId: string): Promise<ActorResponse> {
  return apiFetch<ActorResponse>(`/actors/${actorId}`, {
    method: "GET",
  })
}

export function createActor(data: ActorCreate): Promise<ActorResponse> {
  return apiFetch<ActorResponse>("/actors", {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function updateActor(actorId: string, data: ActorUpdate): Promise<ActorResponse> {
  return apiFetch<ActorResponse>(`/actors/${actorId}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  })
}
