import { apiFetch } from "@/lib/api/client"
import type {
  AcceptanceResultCreate,
  AcceptanceResultResponse,
  AcceptanceSpecCreate,
  AcceptanceSpecResponse,
  TaskCreate,
  TaskDagResponse,
  TaskDetailResponse,
  TaskEdgeCreate,
  TaskEdgeResponse,
  TaskEntityLinkCreate,
  TaskEntityLinkResponse,
  TaskMessageCreate,
  TaskMessageResponse,
  TaskResponse,
  TaskUpdate,
} from "@/lib/types/tasks"

export function listTasks(workspaceId: string, state?: string): Promise<TaskResponse[]> {
  return apiFetch<TaskResponse[]>("/tasks", {
    method: "GET",
    params: {
      workspace_id: workspaceId,
      state,
    },
  })
}

export function getTask(taskId: string): Promise<TaskDetailResponse> {
  return apiFetch<TaskDetailResponse>(`/tasks/${taskId}`, {
    method: "GET",
  })
}

export function createTask(data: TaskCreate): Promise<TaskResponse> {
  return apiFetch<TaskResponse>("/tasks", {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function updateTask(taskId: string, data: TaskUpdate): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(`/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  })
}

export function linkEntity(taskId: string, data: TaskEntityLinkCreate): Promise<TaskEntityLinkResponse> {
  return apiFetch<TaskEntityLinkResponse>(`/tasks/${taskId}/entities`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function createEdge(taskId: string, data: TaskEdgeCreate): Promise<TaskEdgeResponse> {
  return apiFetch<TaskEdgeResponse>(`/tasks/${taskId}/edges`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function addMessage(taskId: string, data: TaskMessageCreate): Promise<TaskMessageResponse> {
  return apiFetch<TaskMessageResponse>(`/tasks/${taskId}/messages`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function addAcceptanceSpec(
  taskId: string,
  data: AcceptanceSpecCreate
): Promise<AcceptanceSpecResponse> {
  return apiFetch<AcceptanceSpecResponse>(`/tasks/${taskId}/acceptance-specs`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function addAcceptanceResult(
  taskId: string,
  data: AcceptanceResultCreate
): Promise<AcceptanceResultResponse> {
  return apiFetch<AcceptanceResultResponse>(`/tasks/${taskId}/acceptance-results`, {
    method: "POST",
    body: JSON.stringify(data),
  })
}

export function getTaskDag(taskId: string): Promise<TaskDagResponse> {
  return apiFetch<TaskDagResponse>(`/tasks/${taskId}/dag`, {
    method: "GET",
  })
}
