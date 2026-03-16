"use client"

import { type FormEvent, useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useUpdateTask } from "@/lib/hooks/use-tasks"
import {
  SUCCESS_MODES,
  TASK_STATES,
  type SuccessMode,
  type TaskState,
} from "@/lib/types/enums"
import type { TaskResponse } from "@/lib/types/tasks"

type TaskEditFormProps = {
  task: TaskResponse
}

type TaskFormState = {
  title: string
  objective: string
  taskType: string
  state: TaskState
  priority: string
  riskLevel: string
  successMode: SuccessMode
  approvalPolicy: string
  assignedExecutionFamily: string
  dueAt: string
}

function formatDatetimeLocal(value: string | null) {
  if (!value) {
    return ""
  }

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return ""
  }

  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 16)
}

function createInitialState(task: TaskResponse): TaskFormState {
  return {
    title: task.title,
    objective: task.objective ?? "",
    taskType: task.task_type ?? "",
    state: task.state,
    priority: String(task.priority ?? 0),
    riskLevel: task.risk_level ?? "",
    successMode: task.success_mode,
    approvalPolicy: task.approval_policy ?? "",
    assignedExecutionFamily: task.assigned_execution_family ?? "",
    dueAt: formatDatetimeLocal(task.due_at),
  }
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return "Unable to save task changes."
}

export function TaskEditForm({ task }: TaskEditFormProps) {
  const updateTask = useUpdateTask()
  const [form, setForm] = useState<TaskFormState>(() => createInitialState(task))

  useEffect(() => {
    setForm(createInitialState(task))
  }, [task])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    const parsedPriority = Number(form.priority)

    try {
      await updateTask.mutateAsync({
        taskId: task.id,
        data: {
          title: form.title.trim(),
          objective: form.objective.trim() || null,
          task_type: form.taskType.trim() || null,
          state: form.state,
          priority: Number.isNaN(parsedPriority) ? task.priority : parsedPriority,
          risk_level: form.riskLevel.trim() || null,
          success_mode: form.successMode,
          approval_policy: form.approvalPolicy.trim() || null,
          assigned_execution_family: form.assignedExecutionFamily.trim() || null,
          due_at: form.dueAt ? new Date(form.dueAt).toISOString() : null,
        },
      })
    } catch {}
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Task Overview</CardTitle>
        <CardDescription>Edit the task metadata and scheduling details.</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="space-y-6" onSubmit={handleSubmit}>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2 md:col-span-2">
              <Label htmlFor="task-title">Title</Label>
              <Input
                id="task-title"
                required
                value={form.title}
                onChange={(event) => setForm((current) => ({ ...current, title: event.target.value }))}
              />
            </div>

            <div className="space-y-2 md:col-span-2">
              <Label htmlFor="task-objective">Objective</Label>
              <Textarea
                id="task-objective"
                value={form.objective}
                onChange={(event) =>
                  setForm((current) => ({ ...current, objective: event.target.value }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-type">Task Type</Label>
              <Input
                id="task-type"
                value={form.taskType}
                onChange={(event) =>
                  setForm((current) => ({ ...current, taskType: event.target.value }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label>State</Label>
              <Select
                value={form.state}
                onValueChange={(value: TaskState) =>
                  setForm((current) => ({ ...current, state: value }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select state" />
                </SelectTrigger>
                <SelectContent>
                  {TASK_STATES.map((state) => (
                    <SelectItem key={state} value={state}>
                      {state}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-priority">Priority</Label>
              <Input
                id="task-priority"
                type="number"
                value={form.priority}
                onChange={(event) =>
                  setForm((current) => ({ ...current, priority: event.target.value }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-risk-level">Risk Level</Label>
              <Input
                id="task-risk-level"
                value={form.riskLevel}
                onChange={(event) =>
                  setForm((current) => ({ ...current, riskLevel: event.target.value }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label>Success Mode</Label>
              <Select
                value={form.successMode}
                onValueChange={(value: SuccessMode) =>
                  setForm((current) => ({ ...current, successMode: value }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select success mode" />
                </SelectTrigger>
                <SelectContent>
                  {SUCCESS_MODES.map((mode) => (
                    <SelectItem key={mode} value={mode}>
                      {mode}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-approval-policy">Approval Policy</Label>
              <Input
                id="task-approval-policy"
                value={form.approvalPolicy}
                onChange={(event) =>
                  setForm((current) => ({ ...current, approvalPolicy: event.target.value }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-execution-family">Assigned Execution Family</Label>
              <Input
                id="task-execution-family"
                value={form.assignedExecutionFamily}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    assignedExecutionFamily: event.target.value,
                  }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-due-at">Due At</Label>
              <Input
                id="task-due-at"
                type="datetime-local"
                value={form.dueAt}
                onChange={(event) =>
                  setForm((current) => ({ ...current, dueAt: event.target.value }))
                }
              />
            </div>
          </div>

          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-destructive">
              {updateTask.error ? getErrorMessage(updateTask.error) : ""}
            </p>
            <Button disabled={updateTask.isPending} type="submit">
              {updateTask.isPending ? "Saving..." : "Save Changes"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
