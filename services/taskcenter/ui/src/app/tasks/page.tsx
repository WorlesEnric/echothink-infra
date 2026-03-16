"use client"

import * as React from "react"

import { TaskBoard } from "@/components/tasks/task-board"
import { TaskCreateDialog } from "@/components/tasks/task-create-dialog"
import { TaskListTable } from "@/components/tasks/task-list-table"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useTasks } from "@/lib/hooks/use-tasks"
import { useWorkspace } from "@/lib/hooks/use-workspace"

type ViewMode = "board" | "list"

function TasksPageSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <div key={index} className="space-y-3 rounded-lg border p-4">
            <Skeleton className="h-5 w-24" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ))}
      </div>
    </div>
  )
}

export default function TasksPage() {
  const { workspaceId } = useWorkspace()
  const [viewMode, setViewMode] = React.useState<ViewMode>("board")
  const tasksQuery = useTasks(workspaceId)

  return (
    <div className="flex h-full flex-col gap-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Tasks</h1>
          <p className="text-sm text-muted-foreground">Track work across every task state.</p>
        </div>

        <TaskCreateDialog />
      </div>

      <Tabs
        value={viewMode}
        onValueChange={(value) => setViewMode(value as ViewMode)}
        className="flex min-h-0 flex-1 flex-col gap-4"
      >
        <TabsList className="w-fit">
          <TabsTrigger value="board">Board</TabsTrigger>
          <TabsTrigger value="list">List</TabsTrigger>
        </TabsList>

        {tasksQuery.isLoading ? (
          <TasksPageSkeleton />
        ) : tasksQuery.error ? (
          <div className="rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
            {tasksQuery.error instanceof Error
              ? tasksQuery.error.message
              : "Failed to load tasks."}
          </div>
        ) : (
          <>
            <TabsContent value="board" className="mt-0 min-h-0 flex-1">
              <TaskBoard tasks={tasksQuery.data ?? []} />
            </TabsContent>

            <TabsContent value="list" className="mt-0 min-h-0 flex-1">
              <TaskListTable tasks={tasksQuery.data ?? []} />
            </TabsContent>
          </>
        )}
      </Tabs>
    </div>
  )
}
