import { apiFetch } from "@/lib/api/client"
import type {
  DispatchAttemptCreate,
  DispatchAttemptResponse,
  DispatchCreate,
  DispatchDetailResponse,
  DispatchResponse,
  DispatchUpdate,
} from "@/lib/types/dispatches"

export function listDispatches(workspaceId?: string): Promise<DispatchResponse[]> {
  return apiFetch<DispatchResponse[]>("/dispatches", {
    method: "GET",
    params: {
      workspace_id: workspaceId,
    },
  })
}

export function getDispatch(dispatchId: string): Promise<DispatchDetailResponse> {
  return apiFetch<DispatchDetailResponse>(`/dispatches/${dispatchId}`, {
    method: "GET",
  })
}

export function createDispatch(data: DispatchCreate): Promise<DispatchResponse> {
  return apiFetch<DispatchResponse>("/dispatches", {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function updateDispatch(dispatchId: string, data: DispatchUpdate): Promise<DispatchResponse> {
  return apiFetch<DispatchResponse>(`/dispatches/${dispatchId}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  })
}

export function addAttempt(
  dispatchId: string,
  data: DispatchAttemptCreate
): Promise<DispatchAttemptResponse> {
  return apiFetch<DispatchAttemptResponse>(`/dispatches/${dispatchId}/attempts`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}
