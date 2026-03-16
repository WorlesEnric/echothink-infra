"use client"

import Link from "next/link"
import { ArrowLeft } from "lucide-react"

import { TaskStateBadge } from "@/components/tasks/task-state-badge"
import { Badge } from "@/components/ui/badge"
import type { TaskResponse } from "@/lib/types/tasks"

type TaskDetailHeaderProps = {
  task: TaskResponse
}

export function TaskDetailHeader({ task }: TaskDetailHeaderProps) {
  return (
    <div className="space-y-3">
      <Link
        href="/tasks"
        className="inline-flex items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" />
        Tasks
      </Link>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight">{task.title}</h1>
          <div className="flex flex-wrap items-center gap-2">
            <TaskStateBadge state={task.state} />
            {task.priority > 0 ? (
              <Badge variant="outline">Priority {task.priority}</Badge>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  )
}
