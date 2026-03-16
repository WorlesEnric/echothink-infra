"use client"

import * as React from "react"
import Link from "next/link"
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { TASK_STATES, type TaskState } from "@/lib/types/enums"
import type { TaskResponse } from "@/lib/types/tasks"

import { TaskStateBadge } from "./task-state-badge"

type SortKey =
  | "title"
  | "state"
  | "priority"
  | "task_type"
  | "assigned_execution_family"
  | "created_at"
  | "updated_at"

type SortDirection = "asc" | "desc"

type SortState = {
  key: SortKey
  direction: SortDirection
}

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

const stateRank = TASK_STATES.reduce<Record<TaskState, number>>((accumulator, state, index) => {
  accumulator[state] = index
  return accumulator
}, {} as Record<TaskState, number>)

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

function SortIcon({ active, direction }: { active: boolean; direction: SortDirection }) {
  if (!active) {
    return <ArrowUpDown className="h-4 w-4" />
  }

  return direction === "asc" ? (
    <ArrowUp className="h-4 w-4" />
  ) : (
    <ArrowDown className="h-4 w-4" />
  )
}

type SortableHeaderProps = {
  label: string
  sortKey: SortKey
  sort: SortState
  onSort: (key: SortKey) => void
}

function SortableHeader({ label, sortKey, sort, onSort }: SortableHeaderProps) {
  const active = sort.key === sortKey

  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className="-ml-3 h-8 gap-1 px-3"
      onClick={() => onSort(sortKey)}
    >
      {label}
      <SortIcon active={active} direction={sort.direction} />
    </Button>
  )
}

type TaskListTableProps = {
  tasks: TaskResponse[]
}

export function TaskListTable({ tasks }: TaskListTableProps) {
  const [sort, setSort] = React.useState<SortState>({
    key: "created_at",
    direction: "desc",
  })

  const sortedTasks = React.useMemo(() => {
    const nextTasks = [...tasks]

    nextTasks.sort((left, right) => {
      let comparison = 0

      switch (sort.key) {
        case "title":
          comparison = left.title.localeCompare(right.title)
          break
        case "state":
          comparison = stateRank[left.state] - stateRank[right.state]
          break
        case "priority":
          comparison = left.priority - right.priority
          break
        case "task_type":
          comparison = (left.task_type ?? "").localeCompare(right.task_type ?? "")
          break
        case "assigned_execution_family":
          comparison = (left.assigned_execution_family ?? "").localeCompare(
            right.assigned_execution_family ?? ""
          )
          break
        case "created_at":
          comparison =
            new Date(left.created_at).getTime() - new Date(right.created_at).getTime()
          break
        case "updated_at":
          comparison =
            new Date(left.updated_at).getTime() - new Date(right.updated_at).getTime()
          break
      }

      return sort.direction === "asc" ? comparison : -comparison
    })

    return nextTasks
  }, [sort, tasks])

  const handleSort = (key: SortKey) => {
    setSort((current) => ({
      key,
      direction: current.key === key && current.direction === "asc" ? "desc" : "asc",
    }))
  }

  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>
              <SortableHeader label="Title" sortKey="title" sort={sort} onSort={handleSort} />
            </TableHead>
            <TableHead>
              <SortableHeader label="State" sortKey="state" sort={sort} onSort={handleSort} />
            </TableHead>
            <TableHead>
              <SortableHeader
                label="Priority"
                sortKey="priority"
                sort={sort}
                onSort={handleSort}
              />
            </TableHead>
            <TableHead>
              <SortableHeader
                label="Type"
                sortKey="task_type"
                sort={sort}
                onSort={handleSort}
              />
            </TableHead>
            <TableHead>
              <SortableHeader
                label="Execution Family"
                sortKey="assigned_execution_family"
                sort={sort}
                onSort={handleSort}
              />
            </TableHead>
            <TableHead>
              <SortableHeader
                label="Created"
                sortKey="created_at"
                sort={sort}
                onSort={handleSort}
              />
            </TableHead>
            <TableHead>
              <SortableHeader
                label="Updated"
                sortKey="updated_at"
                sort={sort}
                onSort={handleSort}
              />
            </TableHead>
          </TableRow>
        </TableHeader>

        <TableBody>
          {sortedTasks.length > 0 ? (
            sortedTasks.map((task) => {
              const createdAt = new Date(task.created_at)
              const updatedAt = new Date(task.updated_at)

              return (
                <TableRow key={task.id}>
                  <TableCell className="max-w-[320px]">
                    <Link href={`/tasks/${task.id}`} className="font-medium hover:underline">
                      <span className="line-clamp-2 break-words">{task.title}</span>
                    </Link>
                  </TableCell>
                  <TableCell>
                    <TaskStateBadge state={task.state} />
                  </TableCell>
                  <TableCell>{task.priority}</TableCell>
                  <TableCell>{task.task_type ?? "—"}</TableCell>
                  <TableCell>{task.assigned_execution_family ?? "—"}</TableCell>
                  <TableCell
                    title={
                      Number.isNaN(createdAt.getTime()) ? undefined : createdAt.toLocaleString()
                    }
                  >
                    {formatTimeAgo(task.created_at)}
                  </TableCell>
                  <TableCell
                    title={
                      Number.isNaN(updatedAt.getTime()) ? undefined : updatedAt.toLocaleString()
                    }
                  >
                    {formatTimeAgo(task.updated_at)}
                  </TableCell>
                </TableRow>
              )
            })
          ) : (
            <TableRow>
              <TableCell colSpan={7} className="h-24 text-center text-muted-foreground">
                No tasks found.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </div>
  )
}
