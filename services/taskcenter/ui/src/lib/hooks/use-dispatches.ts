"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { createDispatch, getDispatch } from "@/lib/api/dispatches";
import type * as DispatchTypes from "@/lib/types/dispatches";

export function useDispatch(dispatchId: string) {
  return useQuery({
    queryKey: ["dispatches", dispatchId],
    queryFn: () => getDispatch(dispatchId),
    enabled: Boolean(dispatchId),
  });
}

export function useCreateDispatch() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: Parameters<typeof createDispatch>[0]) => createDispatch(data),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["dispatches"] });
    },
  });
}
