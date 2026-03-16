"use client"

import Link from "next/link"

import { Badge } from "@/components/ui/badge"
import { Card } from "@/components/ui/card"
import type { TaskResponse } from "@/lib/types/tasks"

import { TaskStateBadge } from "./task-state-badge"

const relativeTimeFormatter = new Intl.RelativeTimeFormat("en", {
  numeric: "auto",
})

const timeDivisions = [
  { amount: 60, unit: "second" },
  { amount: 60, unit: "minute" },
  { amount: 24, unit: "hour" },
  { amount: 7, unit: "day" },
  { amount: 4.34524, unit: "week" },
  { amount: 12, unit: "month" },
  { amount: Number.POSITIVE_INFINITY, unit: "year" },
] as const satisfies Array<{
  amount: number
  unit: Intl.RelativeTimeFormatUnit
}>

function formatTimeAgo(value: string) {
  const timestamp = new Date(value).getTime()

  if (Number.isNaN(timestamp)) {
    return "—"
  }

  let duration = (timestamp - Date.now()) / 1000

  for (const division of timeDivisions) {
    if (Math.abs(duration) < division.amount) {
      return relativeTimeFormatter.format(Math.round(duration), division.unit)
    }

    duration /= division.amount
  }

  return "—"
}

type TaskCardProps = {
  task: TaskResponse
}

export function TaskCard({ task }: TaskCardProps) {
  const createdAt = new Date(task.created_at)

  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <Link
          href={`/tasks/${task.id}`}
          className="min-w-0 flex-1 text-sm font-semibold leading-5 hover:underline"
        >
          <span className="line-clamp-2 break-words">{task.title}</span>
        </Link>

        <TaskStateBadge state={task.state} className="shrink-0" />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {task.priority > 0 ? (
          <Badge variant="outline" className="text-[11px] uppercase tracking-wide">
            P{task.priority}
          </Badge>
        ) : null}

        {task.assigned_execution_family ? (
          <span className="text-xs text-muted-foreground">
            {task.assigned_execution_family}
          </span>
        ) : null}
      </div>

      <div
        className="mt-3 text-xs text-muted-foreground"
        title={Number.isNaN(createdAt.getTime()) ? undefined : createdAt.toLocaleString()}
      >
        Created {formatTimeAgo(task.created_at)}
      </div>
    </Card>
  )
}
