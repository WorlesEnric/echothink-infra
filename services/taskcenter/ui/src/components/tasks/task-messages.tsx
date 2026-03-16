"use client"

import { useMemo } from "react"

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { TaskMessageInput } from "@/components/tasks/task-message-input"
import type { TaskMessageResponse } from "@/lib/types/tasks"

type TaskMessagesProps = {
  messages: TaskMessageResponse[]
  taskId: string
}

function truncateUuid(value: string | null) {
  if (!value) {
    return "system"
  }

  if (value.length <= 12) {
    return value
  }

  return `${value.slice(0, 8)}…${value.slice(-4)}`
}

function formatTimestamp(value: string) {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return value
  }

  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date)
}

export function TaskMessages({ messages, taskId }: TaskMessagesProps) {
  const orderedMessages = useMemo(
    () => [...messages].sort((left, right) => left.created_at.localeCompare(right.created_at)),
    [messages]
  )

  return (
    <Card>
      <CardHeader>
        <CardTitle>Discussion</CardTitle>
        <CardDescription>Track task context, decisions, and handoffs.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {orderedMessages.length > 0 ? (
          <ScrollArea className="h-[420px] rounded-md border">
            <div className="space-y-3 p-4">
              {orderedMessages.map((message) => (
                <div key={message.id} className="rounded-lg border p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">{truncateUuid(message.actor_id)}</span>
                      <Badge variant="outline">{message.message_type}</Badge>
                    </div>
                    <span className="text-xs text-muted-foreground">
                      {formatTimestamp(message.created_at)}
                    </span>
                  </div>
                  <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-foreground">
                    {message.content}
                  </p>
                </div>
              ))}
            </div>
          </ScrollArea>
        ) : (
          <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
            No messages yet. Start the discussion below.
          </div>
        )}

        <TaskMessageInput taskId={taskId} />
      </CardContent>
    </Card>
  )
}
