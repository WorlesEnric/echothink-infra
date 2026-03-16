"use client";

import { ExternalLink } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import type { EventResponse } from "@/lib/types/events";
import { cn } from "@/lib/utils";

const SOURCE_STYLES: Record<string, { badge: string; dot: string }> = {
  outline: {
    badge:
      "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-300",
    dot: "bg-blue-500",
  },
  gitlab: {
    badge:
      "border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-900 dark:bg-orange-950/40 dark:text-orange-300",
    dot: "bg-orange-500",
  },
  clawcluster: {
    badge:
      "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/40 dark:text-violet-300",
    dot: "bg-violet-500",
  },
  n8n: {
    badge:
      "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300",
    dot: "bg-emerald-500",
  },
  dify: {
    badge:
      "border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700 dark:border-fuchsia-900 dark:bg-fuchsia-950/40 dark:text-fuchsia-300",
    dot: "bg-fuchsia-500",
  },
  hatchet: {
    badge:
      "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300",
    dot: "bg-amber-500",
  },
  supabase: {
    badge:
      "border-green-200 bg-green-50 text-green-700 dark:border-green-900 dark:bg-green-950/40 dark:text-green-300",
    dot: "bg-green-500",
  },
};

const DEFAULT_SOURCE_STYLE = {
  badge:
    "border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-950/40 dark:text-slate-300",
  dot: "bg-slate-500",
};

const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

type EventCardProps = {
  event: EventResponse;
};

function formatObservedAt(observedAt: string) {
  const parsedDate = new Date(observedAt);

  if (Number.isNaN(parsedDate.getTime())) {
    return observedAt;
  }

  return dateTimeFormatter.format(parsedDate);
}

export function EventCard({ event }: EventCardProps) {
  const sourceStyle = SOURCE_STYLES[event.source_component] ?? DEFAULT_SOURCE_STYLE;
  const payloadJson = JSON.stringify(event.payload_json ?? {}, null, 2);

  return (
    <article className="relative pl-10">
      <div
        aria-hidden="true"
        className={cn(
          "absolute left-[0.4375rem] top-6 h-3 w-3 rounded-full border-2 border-background shadow-sm",
          sourceStyle.dot,
        )}
      />

      <Card>
        <CardContent className="p-4">
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline" className={sourceStyle.badge}>
                    {event.source_component}
                  </Badge>
                  <span className="text-sm font-medium text-foreground">
                    {event.event_type}
                  </span>
                </div>

                {event.display_name ? (
                  <p className="text-sm text-foreground">{event.display_name}</p>
                ) : null}

                {event.actor_ref ? (
                  <p className="text-sm text-muted-foreground">{event.actor_ref}</p>
                ) : null}
              </div>

              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <time dateTime={event.observed_at}>
                  {formatObservedAt(event.observed_at)}
                </time>
                {event.deep_link ? (
                  <a
                    href={event.deep_link}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center rounded-md p-1 transition-colors hover:bg-muted hover:text-foreground"
                    aria-label="Open event deep link"
                  >
                    <ExternalLink className="h-4 w-4" />
                  </a>
                ) : null}
              </div>
            </div>

            <details className="group rounded-md border border-dashed">
              <summary className="cursor-pointer list-none px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground [&::-webkit-details-marker]:hidden">
                <span className="group-open:hidden">Show payload JSON</span>
                <span className="hidden group-open:inline">Hide payload JSON</span>
              </summary>
              <div className="border-t px-3 py-3">
                <pre className="overflow-x-auto rounded-md bg-muted p-4 text-xs leading-6 text-foreground">
                  {payloadJson}
                </pre>
              </div>
            </details>
          </div>
        </CardContent>
      </Card>
    </article>
  );
}
