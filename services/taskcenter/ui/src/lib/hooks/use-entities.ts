"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  addAlias,
  createEntity,
  getEntity,
  listEntities,
  searchEntities,
  updateEntity,
} from "@/lib/api/entities";
import type { OntologyType } from "@/lib/types/enums";

type UpdateEntityVariables = {
  entityId: Parameters<typeof updateEntity>[0];
  data: Parameters<typeof updateEntity>[1];
};

type AddAliasVariables = {
  entityId: Parameters<typeof addAlias>[0];
  data: Parameters<typeof addAlias>[1];
};

export function useEntities(workspaceId: string, ontologyType?: OntologyType) {
  return useQuery({
    queryKey: ["entities", workspaceId, { ontologyType }],
    queryFn: () => listEntities(workspaceId, ontologyType),
    enabled: Boolean(workspaceId),
  });
}

export function useEntity(entityId: string) {
  return useQuery({
    queryKey: ["entities", entityId],
    queryFn: () => getEntity(entityId),
    enabled: Boolean(entityId),
  });
}

export function useEntitySearch(
  query: string,
  workspaceId: string,
  ontologyType?: OntologyType,
) {
  return useQuery({
    queryKey: ["entities", "search", { query, workspaceId, ontologyType }],
    queryFn: () =>
      searchEntities({ query, workspace_id: workspaceId, ontology_type: ontologyType }),
    enabled: query.length >= 2 && Boolean(workspaceId),
  });
}

export function useCreateEntity() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: Parameters<typeof createEntity>[0]) => createEntity(data),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["entities"] });
    },
  });
}

export function useUpdateEntity() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ entityId, data }: UpdateEntityVariables) =>
      updateEntity(entityId, data),
    onSuccess: async (_, { entityId }) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["entities"] }),
        queryClient.invalidateQueries({ queryKey: ["entities", entityId] }),
      ]);
    },
  });
}

export function useAddAlias() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ entityId, data }: AddAliasVariables) => addAlias(entityId, data),
    onSuccess: async (_, { entityId }) => {
      await queryClient.invalidateQueries({ queryKey: ["entities", entityId] });
    },
  });
}
