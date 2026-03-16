"use client";

import * as React from "react";

import { EventFilters } from "@/components/events/event-filters";
import { EventTimeline } from "@/components/events/event-timeline";
import { Skeleton } from "@/components/ui/skeleton";
import { useEvents } from "@/lib/hooks/use-events";
import { useWorkspace } from "@/lib/hooks/use-workspace";

function EventTimelineSkeleton() {
  return (
    <div className="relative space-y-4">
      <div
        aria-hidden="true"
        className="absolute bottom-0 left-4 top-0 w-px bg-border"
      />
      {Array.from({ length: 4 }).map((_, index) => (
        <div key={index} className="relative pl-10">
          <Skeleton className="absolute left-[0.4375rem] top-6 h-3 w-3 rounded-full" />
          <div className="rounded-lg border bg-card p-4 shadow-sm">
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Skeleton className="h-5 w-20 rounded-full" />
                    <Skeleton className="h-4 w-32" />
                  </div>
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="h-4 w-28" />
                </div>
                <Skeleton className="h-4 w-36" />
              </div>
              <Skeleton className="h-24 w-full" />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function EventsPage() {
  const { workspaceId } = useWorkspace();
  const [sourceComponent, setSourceComponent] = React.useState<string>();
  const eventsQuery = useEvents(workspaceId, sourceComponent);

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Events</h1>
          <p className="text-sm text-muted-foreground">
            Timeline of observed activity across connected systems.
          </p>
        </div>

        <EventFilters
          sourceComponent={sourceComponent}
          onSourceComponentChange={setSourceComponent}
        />
      </div>

      {eventsQuery.isPending ? <EventTimelineSkeleton /> : null}

      {!eventsQuery.isPending && eventsQuery.error ? (
        <div className="rounded-lg border border-dashed border-destructive/40 bg-destructive/5 px-6 py-10 text-center text-sm text-destructive">
          {eventsQuery.error instanceof Error
            ? eventsQuery.error.message
            : "Failed to load events."}
        </div>
      ) : null}

      {!eventsQuery.isPending && !eventsQuery.error ? (
        <EventTimeline events={eventsQuery.data ?? []} />
      ) : null}
    </div>
  );
}
