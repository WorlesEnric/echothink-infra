"use client";

import { Plus } from "lucide-react";

import { ActorFormDialog } from "@/components/actors/actor-form-dialog";
import { ActorList } from "@/components/actors/actor-list";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useActors } from "@/lib/hooks/use-actors";
import { useWorkspace } from "@/lib/hooks/use-workspace";

function ActorsPageSkeleton() {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div className="space-y-2">
          <Skeleton className="h-9 w-32" />
          <Skeleton className="h-4 w-64" />
        </div>
        <Skeleton className="h-10 w-32" />
      </div>

      <div className="rounded-md border p-4">
        {Array.from({ length: 5 }).map((_, index) => (
          <div
            key={index}
            className="grid grid-cols-[1.5fr_1fr_1.2fr_1.3fr_1fr_96px] gap-4 border-b py-4 last:border-b-0"
          >
            {Array.from({ length: 6 }).map((__, cellIndex) => (
              <Skeleton key={cellIndex} className="h-4 w-full" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function ActorsPage() {
  const { workspaceId } = useWorkspace();
  const { data: actors, isLoading, error } = useActors(workspaceId);

  if (isLoading) {
    return <ActorsPageSkeleton />;
  }

  if (error) {
    return (
      <div className="space-y-4">
        <h1 className="text-3xl font-semibold tracking-tight">Actors</h1>
        <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-6 text-sm text-destructive">
          Failed to load actors for the current workspace.
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight">Actors</h1>
          <p className="text-muted-foreground">
            Manage human, agent, service, and automation identities for this workspace.
          </p>
        </div>

        <ActorFormDialog
          trigger={
            <Button type="button">
              <Plus className="h-4 w-4" />
              New Actor
            </Button>
          }
        />
      </div>

      <ActorList actors={actors ?? []} />
    </div>
  );
}
