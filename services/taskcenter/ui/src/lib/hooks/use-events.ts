"use client";

import { useQuery } from "@tanstack/react-query";

import { getEvent, listEvents } from "@/lib/api/events";
import type * as EventTypes from "@/lib/types/events";

export function useEvents(workspaceId: string, sourceComponent?: string) {
  return useQuery({
    queryKey: ["events", workspaceId, { sourceComponent }],
    queryFn: () => listEvents(workspaceId, sourceComponent),
    enabled: Boolean(workspaceId),
  });
}

export function useEvent(eventId: string) {
  return useQuery({
    queryKey: ["events", eventId],
    queryFn: () => getEvent(eventId),
    enabled: Boolean(eventId),
  });
}
