"use client"

import * as React from "react"
import { ChevronDown, ChevronRight } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { TASK_STATE_LABELS, type TaskState } from "@/lib/types/enums"
import type { TaskResponse } from "@/lib/types/tasks"

import { TaskCard } from "./task-card"

const COLUMN_ORDER: TaskState[] = [
  "draft",
  "ready",
  "scheduled",
  "dispatched",
  "running",
  "blocked",
  "awaiting_human",
  "awaiting_agent",
  "succeeded",
  "failed",
  "cancelled",
]

const terminalStates = new Set<TaskState>(["succeeded", "failed", "cancelled"])

const defaultCollapsedColumns: Record<TaskState, boolean> = {
  draft: false,
  ready: false,
  scheduled: false,
  dispatched: false,
  running: false,
  blocked: false,
  awaiting_human: false,
  awaiting_agent: false,
  succeeded: true,
  failed: true,
  cancelled: true,
}

type TaskBoardProps = {
  tasks: TaskResponse[]
}

export function TaskBoard({ tasks }: TaskBoardProps) {
  const [collapsedColumns, setCollapsedColumns] = React.useState(defaultCollapsedColumns)

  const groupedTasks = React.useMemo(() => {
    const groups = Object.fromEntries(
      COLUMN_ORDER.map((state) => [state, [] as TaskResponse[]])
    ) as Record<TaskState, TaskResponse[]>

    for (const task of tasks) {
      groups[task.state].push(task)
    }

    return groups
  }, [tasks])

  return (
    <div className="overflow-x-auto rounded-lg border">
      <div className="flex min-h-[32rem]">
        {COLUMN_ORDER.map((state) => {
          const isTerminal = terminalStates.has(state)
          const isCollapsed = collapsedColumns[state]
          const stateTasks = groupedTasks[state]

          return (
            <section
              key={state}
              className="flex min-h-[32rem] min-w-[280px] flex-col border-r last:border-r-0"
            >
              <div className="flex items-center justify-between gap-2 border-b px-4 py-3">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-semibold">{TASK_STATE_LABELS[state]}</h2>
                  <Badge variant="secondary">{stateTasks.length}</Badge>
                </div>

                {isTerminal ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2"
                    onClick={() =>
                      setCollapsedColumns((current) => ({
                        ...current,
                        [state]: !current[state],
                      }))
                    }
                  >
                    {isCollapsed ? (
                      <ChevronRight className="h-4 w-4" />
                    ) : (
                      <ChevronDown className="h-4 w-4" />
                    )}
                    <span className="sr-only">
                      {isCollapsed ? "Expand" : "Collapse"} {TASK_STATE_LABELS[state]}
                    </span>
                  </Button>
                ) : null}
              </div>

              {isCollapsed ? (
                <div className="flex flex-1 items-center justify-center px-4 py-6 text-sm text-muted-foreground">
                  Column collapsed
                </div>
              ) : (
                <ScrollArea className="h-[32rem] flex-1">
                  <div className="space-y-3 p-4">
                    {stateTasks.length > 0 ? (
                      stateTasks.map((task) => <TaskCard key={task.id} task={task} />)
                    ) : (
                      <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
                        No tasks in {TASK_STATE_LABELS[state].toLowerCase()}.
                      </div>
                    )}
                  </div>
                </ScrollArea>
              )}
            </section>
          )
        })}
      </div>
    </div>
  )
}
