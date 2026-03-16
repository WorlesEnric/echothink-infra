"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  addAcceptanceResult,
  addAcceptanceSpec,
  addMessage,
  createEdge,
  createTask,
  getTask,
  getTaskDag,
  linkEntity,
  listTasks,
  updateTask,
} from "@/lib/api/tasks";
import type * as TaskTypes from "@/lib/types/tasks";

type UpdateTaskVariables = {
  taskId: Parameters<typeof updateTask>[0];
  data: Parameters<typeof updateTask>[1];
};

type LinkEntityVariables = {
  taskId: Parameters<typeof linkEntity>[0];
  data: Parameters<typeof linkEntity>[1];
};

type CreateEdgeVariables = {
  taskId: Parameters<typeof createEdge>[0];
  data: Parameters<typeof createEdge>[1];
};

type AddMessageVariables = {
  taskId: Parameters<typeof addMessage>[0];
  data: Parameters<typeof addMessage>[1];
};

type AddAcceptanceSpecVariables = {
  taskId: Parameters<typeof addAcceptanceSpec>[0];
  data: Parameters<typeof addAcceptanceSpec>[1];
};

type AddAcceptanceResultVariables = {
  taskId: Parameters<typeof addAcceptanceResult>[0];
  data: Parameters<typeof addAcceptanceResult>[1];
};

export function useTasks(workspaceId: string, state?: string) {
  return useQuery({
    queryKey: ["tasks", workspaceId, { state }],
    queryFn: () => listTasks(workspaceId, state),
    enabled: Boolean(workspaceId),
  });
}

export function useTask(taskId: string) {
  return useQuery({
    queryKey: ["tasks", taskId],
    queryFn: () => getTask(taskId),
    enabled: Boolean(taskId),
  });
}

export function useTaskDag(taskId: string) {
  return useQuery({
    queryKey: ["tasks", taskId, "dag"],
    queryFn: () => getTaskDag(taskId),
    enabled: Boolean(taskId),
  });
}

export function useCreateTask() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: Parameters<typeof createTask>[0]) => createTask(data),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useUpdateTask() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: UpdateTaskVariables) => updateTask(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tasks"] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", taskId] }),
      ]);
    },
  });
}

export function useLinkEntity() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: LinkEntityVariables) => linkEntity(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await queryClient.invalidateQueries({ queryKey: ["tasks", taskId] });
    },
  });
}

export function useCreateEdge() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: CreateEdgeVariables) => createEdge(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tasks", taskId] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", taskId, "dag"] }),
      ]);
    },
  });
}

export function useAddMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: AddMessageVariables) => addMessage(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await queryClient.invalidateQueries({ queryKey: ["tasks", taskId] });
    },
  });
}

export function useAddAcceptanceSpec() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: AddAcceptanceSpecVariables) =>
      addAcceptanceSpec(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await queryClient.invalidateQueries({ queryKey: ["tasks", taskId] });
    },
  });
}

export function useAddAcceptanceResult() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ taskId, data }: AddAcceptanceResultVariables) =>
      addAcceptanceResult(taskId, data),
    onSuccess: async (_, { taskId }) => {
      await queryClient.invalidateQueries({ queryKey: ["tasks", taskId] });
    },
  });
}
