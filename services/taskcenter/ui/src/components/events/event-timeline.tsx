"use client";

import * as React from "react";

import { EventCard } from "@/components/events/event-card";
import type { EventResponse } from "@/lib/types/events";

type EventTimelineProps = {
  events: EventResponse[];
};

export function EventTimeline({ events }: EventTimelineProps) {
  const sortedEvents = React.useMemo(
    () =>
      [...events].sort(
        (left, right) =>
          new Date(right.observed_at).getTime() -
          new Date(left.observed_at).getTime(),
      ),
    [events],
  );

  if (sortedEvents.length === 0) {
    return (
      <div className="rounded-lg border border-dashed bg-muted/20 px-6 py-12 text-center text-sm text-muted-foreground">
        No events found for the selected filters.
      </div>
    );
  }

  return (
    <div className="relative">
      <div
        aria-hidden="true"
        className="absolute bottom-0 left-4 top-0 w-px bg-border"
      />
      <div className="space-y-4">
        {sortedEvents.map((event) => (
          <EventCard key={event.id} event={event} />
        ))}
      </div>
    </div>
  );
}
