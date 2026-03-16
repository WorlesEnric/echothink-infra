"use client"

import { Badge } from "@/components/ui/badge"
import {
  TASK_STATE_COLORS,
  TASK_STATE_LABELS,
  type TaskState,
} from "@/lib/types/enums"
import { cn } from "@/lib/utils"

type TaskStateBadgeProps = {
  state: TaskState
  className?: string
}

export function TaskStateBadge({ state, className }: TaskStateBadgeProps) {
  return (
    <Badge
      variant="outline"
      className={cn("border-transparent", TASK_STATE_COLORS[state], className)}
    >
      {TASK_STATE_LABELS[state]}
    </Badge>
  )
}
