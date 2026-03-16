"use client";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const dispatchStateClasses: Record<string, string> = {
  pending: "bg-gray-100 text-gray-800 hover:bg-gray-100 dark:bg-gray-800 dark:text-gray-300",
  dispatched:
    "bg-blue-100 text-blue-800 hover:bg-blue-100 dark:bg-blue-900 dark:text-blue-300",
  running:
    "bg-yellow-100 text-yellow-800 hover:bg-yellow-100 dark:bg-yellow-900 dark:text-yellow-300",
  succeeded:
    "bg-green-100 text-green-800 hover:bg-green-100 dark:bg-green-900 dark:text-green-300",
  failed: "bg-red-100 text-red-800 hover:bg-red-100 dark:bg-red-900 dark:text-red-300",
  cancelled:
    "bg-gray-100 text-gray-600 hover:bg-gray-100 dark:bg-gray-900 dark:text-gray-400",
};

function formatStateLabel(state: string) {
  return state
    .replace(/[_-]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function DispatchStatusBadge({ state }: { state: string }) {
  return (
    <Badge
      className={cn(
        "border-transparent capitalize",
        dispatchStateClasses[state] ??
          "bg-muted text-muted-foreground hover:bg-muted dark:bg-muted dark:text-muted-foreground",
      )}
    >
      {formatStateLabel(state)}
    </Badge>
  );
}
