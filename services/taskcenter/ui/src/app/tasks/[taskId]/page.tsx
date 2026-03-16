"use client"

import { useParams } from "next/navigation"

import { TaskAcceptance } from "@/components/tasks/task-acceptance"
import { TaskDag } from "@/components/tasks/task-dag"
import { TaskDetailHeader } from "@/components/tasks/task-detail-header"
import { TaskDispatches } from "@/components/tasks/task-dispatches"
import { TaskEditForm } from "@/components/tasks/task-edit-form"
import { TaskEntities } from "@/components/tasks/task-entities"
import { TaskMessages } from "@/components/tasks/task-messages"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useTask } from "@/lib/hooks/use-tasks"

function getErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return "Unable to load task details."
}

function TaskDetailLoading() {
  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Skeleton className="h-5 w-20" />
        <Skeleton className="h-10 w-2/3" />
        <div className="flex gap-2">
          <Skeleton className="h-6 w-24" />
          <Skeleton className="h-6 w-24" />
        </div>
      </div>

      <div className="space-y-4">
        <Skeleton className="h-10 w-full max-w-3xl" />
        <Skeleton className="h-[520px] w-full" />
      </div>
    </div>
  )
}

export default function TaskDetailPage() {
  const params = useParams<{ taskId: string }>()
  const taskId = Array.isArray(params.taskId) ? params.taskId[0] : params.taskId
  const taskQuery = useTask(taskId ?? "")

  if (!taskId) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Task not found</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">A task id is required.</p>
        </CardContent>
      </Card>
    )
  }

  if (taskQuery.isLoading) {
    return <TaskDetailLoading />
  }

  if (taskQuery.error || !taskQuery.data) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Unable to load task</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-destructive">{getErrorMessage(taskQuery.error)}</p>
        </CardContent>
      </Card>
    )
  }

  const detail = taskQuery.data

  return (
    <div className="space-y-6">
      <TaskDetailHeader task={detail.task} />

      <Tabs className="space-y-6" defaultValue="overview">
        <TabsList className="flex h-auto w-full flex-wrap justify-start gap-2 bg-transparent p-0">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="discussion">Discussion</TabsTrigger>
          <TabsTrigger value="entities">Entities</TabsTrigger>
          <TabsTrigger value="dag">DAG</TabsTrigger>
          <TabsTrigger value="acceptance">Acceptance</TabsTrigger>
          <TabsTrigger value="dispatches">Dispatches</TabsTrigger>
        </TabsList>

        <TabsContent className="mt-0" value="overview">
          <TaskEditForm task={detail.task} />
        </TabsContent>

        <TabsContent className="mt-0" value="discussion">
          <TaskMessages messages={detail.messages} taskId={taskId} />
        </TabsContent>

        <TabsContent className="mt-0" value="entities">
          <TaskEntities entities={detail.entities} taskId={taskId} />
        </TabsContent>

        <TabsContent className="mt-0" value="dag">
          <TaskDag taskId={taskId} />
        </TabsContent>

        <TabsContent className="mt-0" value="acceptance">
          <TaskAcceptance taskId={taskId} />
        </TabsContent>

        <TabsContent className="mt-0" value="dispatches">
          <TaskDispatches taskId={taskId} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
