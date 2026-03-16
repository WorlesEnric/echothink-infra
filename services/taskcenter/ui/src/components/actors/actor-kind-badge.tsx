"use client";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { ActorKind } from "@/lib/types/enums";

const actorKindClasses: Record<ActorKind, string> = {
  human: "bg-blue-100 text-blue-800 hover:bg-blue-100 dark:bg-blue-900 dark:text-blue-300",
  agent:
    "bg-purple-100 text-purple-800 hover:bg-purple-100 dark:bg-purple-900 dark:text-purple-300",
  service:
    "bg-orange-100 text-orange-800 hover:bg-orange-100 dark:bg-orange-900 dark:text-orange-300",
  automation:
    "bg-green-100 text-green-800 hover:bg-green-100 dark:bg-green-900 dark:text-green-300",
};

function formatKindLabel(kind: string) {
  return kind
    .replace(/[_-]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function ActorKindBadge({ kind }: { kind: ActorKind }) {
  return (
    <Badge className={cn("border-transparent", actorKindClasses[kind])}>
      {formatKindLabel(kind)}
    </Badge>
  );
}
