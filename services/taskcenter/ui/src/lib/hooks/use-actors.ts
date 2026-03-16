"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  createActor,
  getActor,
  listActors,
  updateActor,
} from "@/lib/api/actors";
import type * as ActorTypes from "@/lib/types/actors";

type UpdateActorVariables = {
  actorId: Parameters<typeof updateActor>[0];
  data: Parameters<typeof updateActor>[1];
};

export function useActors(workspaceId: string) {
  return useQuery({
    queryKey: ["actors", workspaceId],
    queryFn: () => listActors(workspaceId),
    enabled: Boolean(workspaceId),
  });
}

export function useActor(actorId: string) {
  return useQuery({
    queryKey: ["actors", actorId],
    queryFn: () => getActor(actorId),
    enabled: Boolean(actorId),
  });
}

export function useCreateActor() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: Parameters<typeof createActor>[0]) => createActor(data),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["actors"] });
    },
  });
}

export function useUpdateActor() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ actorId, data }: UpdateActorVariables) => updateActor(actorId, data),
    onSuccess: async (_, { actorId }) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["actors"] }),
        queryClient.invalidateQueries({ queryKey: ["actors", actorId] }),
      ]);
    },
  });
}
