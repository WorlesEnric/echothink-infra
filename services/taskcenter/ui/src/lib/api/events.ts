import { apiFetch } from "@/lib/api/client"
import type { EventDetailResponse, EventResponse, ObservationEnvelope } from "@/lib/types/events"

export function listEvents(workspaceId: string, sourceComponent?: string): Promise<EventResponse[]> {
  return apiFetch<EventResponse[]>("/events", {
    method: "GET",
    params: {
      workspace_id: workspaceId,
      source_component: sourceComponent,
    },
  })
}

export function getEvent(eventId: string): Promise<EventDetailResponse> {
  return apiFetch<EventDetailResponse>(`/events/${eventId}`, {
    method: "GET",
  })
}

export function ingestEvent(data: ObservationEnvelope): Promise<EventResponse> {
  return apiFetch<EventResponse>("/events/ingest", {
    method: "POST",
    body: JSON.stringify(data),
  })
}
