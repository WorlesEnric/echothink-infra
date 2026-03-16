"use client";

import * as React from "react";
import { usePathname } from "next/navigation";

import { useWorkspace } from "@/lib/hooks/use-workspace";
import { cn } from "@/lib/utils";

const routeLabels: Record<string, string> = {
  tasks: "Tasks",
  entities: "Entities",
  events: "Events",
  dispatches: "Dispatches",
  actors: "Actors",
};

function formatSegment(segment: string) {
  const decodedSegment = decodeURIComponent(segment);
  const knownLabel = routeLabels[decodedSegment];

  if (knownLabel) {
    return knownLabel;
  }

  if (decodedSegment.length > 12) {
    return `${decodedSegment.slice(0, 8)}…${decodedSegment.slice(-4)}`;
  }

  return decodedSegment
    .replace(/[-_]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function truncateWorkspaceId(workspaceId: string) {
  if (workspaceId.length <= 16) {
    return workspaceId;
  }

  return `${workspaceId.slice(0, 8)}…${workspaceId.slice(-4)}`;
}

export function Header() {
  const pathname = usePathname();
  const { workspaceId } = useWorkspace();

  const breadcrumbs = React.useMemo(() => {
    const segments = pathname.split("/").filter(Boolean);

    if (segments.length === 0) {
      return ["Task Center"];
    }

    return segments.map(formatSegment);
  }, [pathname]);

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b px-6">
      <nav className="flex items-center gap-2 text-sm font-medium">
        {breadcrumbs.map((breadcrumb, index) => (
          <React.Fragment key={`${breadcrumb}-${index}`}>
            {index > 0 ? <span className="text-muted-foreground">/</span> : null}
            <span
              className={cn(
                index === breadcrumbs.length - 1
                  ? "text-foreground"
                  : "text-muted-foreground",
              )}
            >
              {breadcrumb}
            </span>
          </React.Fragment>
        ))}
      </nav>

      <div className="text-sm text-muted-foreground">
        Workspace {truncateWorkspaceId(workspaceId)}
      </div>
    </header>
  );
}
