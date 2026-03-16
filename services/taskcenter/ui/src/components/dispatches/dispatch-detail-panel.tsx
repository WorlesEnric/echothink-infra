"use client";

import Link from "next/link";

import { DispatchStatusBadge } from "@/components/dispatches/dispatch-status-badge";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useDispatch } from "@/lib/hooks/use-dispatches";

function formatDateTime(value?: string | null) {
  if (!value) {
    return "-";
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString();
}

function formatLabel(value: string) {
  return value
    .replace(/[_-]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function JsonBlock({ value }: { value: Record<string, unknown> }) {
  return (
    <details className="rounded-md border bg-muted/30">
      <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
        View JSON
      </summary>
      <pre className="overflow-x-auto border-t px-3 py-3 text-xs leading-6 text-muted-foreground">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}

function MetadataItem({
  label,
  value,
  className,
}: {
  label: string;
  value: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <dt className="text-sm font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-2 text-sm text-foreground">{value}</dd>
    </div>
  );
}

function DispatchDetailSkeleton() {
  return (
    <div className="space-y-8">
      <div className="space-y-4">
        <Skeleton className="h-7 w-48" />
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 8 }).map((_, index) => (
            <div key={index} className="space-y-2">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-5 w-full" />
            </div>
          ))}
        </div>
      </div>

      <div className="space-y-4">
        <Skeleton className="h-7 w-40" />
        {Array.from({ length: 2 }).map((_, index) => (
          <div key={index} className="rounded-lg border p-5">
            <div className="space-y-3">
              <Skeleton className="h-5 w-56" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function DispatchDetailPanel({ dispatchId }: { dispatchId: string }) {
  const { data, isLoading, error } = useDispatch(dispatchId);

  if (isLoading) {
    return <DispatchDetailSkeleton />;
  }

  if (error) {
    return (
      <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-6 text-sm text-destructive">
        Failed to load dispatch {dispatchId}.
      </div>
    );
  }

  if (!data) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
        Dispatch details are unavailable.
      </div>
    );
  }

  const { dispatch, attempts } = data;

  return (
    <div className="space-y-8">
      <section className="space-y-4">
        <div className="space-y-1">
          <h2 className="text-2xl font-semibold tracking-tight">Dispatch Metadata</h2>
          <p className="text-sm text-muted-foreground">
            Details for dispatch <span className="font-mono">{dispatch.id}</span>.
          </p>
        </div>

        <dl className="grid gap-6 rounded-lg border p-6 md:grid-cols-2">
          <MetadataItem label="ID" value={<span className="font-mono">{dispatch.id}</span>} />
          <MetadataItem
            label="Task ID"
            value={
              <Link
                href={`/tasks/${dispatch.task_id}`}
                className="font-mono text-primary hover:underline"
              >
                {dispatch.task_id}
              </Link>
            }
          />
          <MetadataItem
            label="Workspace ID"
            value={<span className="font-mono">{dispatch.workspace_id}</span>}
          />
          <MetadataItem label="Target" value={<Badge variant="outline">{formatLabel(dispatch.target)}</Badge>} />
          <MetadataItem label="State" value={<DispatchStatusBadge state={dispatch.state} />} />
          <MetadataItem label="Execution Family" value={dispatch.execution_family ?? "-"} />
          <MetadataItem label="Created At" value={formatDateTime(dispatch.created_at)} />
          <MetadataItem label="Updated At" value={formatDateTime(dispatch.updated_at)} />
          <MetadataItem
            label="Payload JSON"
            value={<JsonBlock value={dispatch.payload_json} />}
            className="md:col-span-2"
          />
        </dl>
      </section>

      <section className="space-y-4">
        <div className="space-y-1">
          <h2 className="text-2xl font-semibold tracking-tight">Attempts</h2>
          <p className="text-sm text-muted-foreground">
            Execution history for this dispatch.
          </p>
        </div>

        {attempts.length > 0 ? (
          <div className="space-y-6">
            {attempts.map((attempt, index) => (
              <div key={attempt.id} className="relative pl-8">
                {index < attempts.length - 1 ? (
                  <div className="absolute left-3 top-8 h-[calc(100%-0.5rem)] w-px bg-border" />
                ) : null}

                <div className="absolute left-0 top-1 flex h-6 w-6 items-center justify-center rounded-full border bg-background">
                  <div className="h-2.5 w-2.5 rounded-full bg-primary" />
                </div>

                <div className="rounded-lg border p-5">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <h3 className="text-base font-semibold">
                        Attempt {attempt.attempt_number}
                      </h3>
                      <p className="text-sm text-muted-foreground">
                        Started {formatDateTime(attempt.started_at)}
                      </p>
                    </div>
                    <DispatchStatusBadge state={attempt.status} />
                  </div>

                  <dl className="mt-4 grid gap-4 md:grid-cols-2">
                    <MetadataItem label="Started At" value={formatDateTime(attempt.started_at)} />
                    <MetadataItem
                      label="Completed At"
                      value={formatDateTime(attempt.completed_at)}
                    />
                    {attempt.error_message ? (
                      <MetadataItem
                        label="Error Message"
                        value={attempt.error_message}
                        className="md:col-span-2"
                      />
                    ) : null}
                    <MetadataItem
                      label="Response JSON"
                      value={<JsonBlock value={attempt.response_json} />}
                      className="md:col-span-2"
                    />
                  </dl>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
            No dispatch attempts have been recorded yet.
          </div>
        )}
      </section>
    </div>
  );
}
