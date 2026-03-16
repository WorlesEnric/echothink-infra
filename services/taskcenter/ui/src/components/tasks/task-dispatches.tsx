"use client"

import { Send } from "lucide-react"

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"

type TaskDispatchesProps = {
  taskId: string
}

export function TaskDispatches({ taskId }: TaskDispatchesProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Dispatch History</CardTitle>
        <CardDescription>Task {taskId.slice(0, 8)} dispatch activity.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex items-center gap-3 rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
          <Send className="h-4 w-4" />
          Dispatch history will appear here once dispatches are created for this task.
        </div>
      </CardContent>
    </Card>
  )
}
