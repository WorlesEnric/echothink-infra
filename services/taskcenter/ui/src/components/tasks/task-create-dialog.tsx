"use client"

import * as React from "react"
import { Plus } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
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
import { useCreateTask } from "@/lib/hooks/use-tasks"
import { useWorkspace } from "@/lib/hooks/use-workspace"
import {
  SUCCESS_MODES,
  TASK_STATE_LABELS,
  TASK_STATES,
  type SuccessMode,
  type TaskState,
} from "@/lib/types/enums"

type FormState = {
  title: string
  objective: string
  task_type: string
  state: TaskState
  priority: string
  success_mode: SuccessMode
  assigned_execution_family: string
}

const initialFormState: FormState = {
  title: "",
  objective: "",
  task_type: "",
  state: "draft",
  priority: "0",
  success_mode: "best_effort",
  assigned_execution_family: "",
}

function formatLabel(value: string) {
  return value
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ")
}

export function TaskCreateDialog() {
  const { workspaceId } = useWorkspace()
  const createTask = useCreateTask()
  const [open, setOpen] = React.useState(false)
  const [form, setForm] = React.useState<FormState>(initialFormState)

  const handleOpenChange = React.useCallback(
    (nextOpen: boolean) => {
      setOpen(nextOpen)

      if (!nextOpen && !createTask.isPending) {
        setForm(initialFormState)
        createTask.reset()
      }
    },
    [createTask]
  )

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    const trimmedTitle = form.title.trim()
    if (!trimmedTitle) {
      return
    }

    const parsedPriority = Number.parseInt(form.priority, 10)

    createTask.mutate(
      {
        workspace_id: workspaceId,
        title: trimmedTitle,
        objective: form.objective.trim() || undefined,
        task_type: form.task_type.trim() || undefined,
        state: form.state,
        priority: Number.isNaN(parsedPriority) ? 0 : parsedPriority,
        success_mode: form.success_mode,
        assigned_execution_family:
          form.assigned_execution_family.trim() || undefined,
      },
      {
        onSuccess: () => {
          setForm(initialFormState)
          setOpen(false)
        },
      }
    )
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button>
          <Plus className="h-4 w-4" />
          New Task
        </Button>
      </DialogTrigger>

      <DialogContent className="max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Create Task</DialogTitle>
        </DialogHeader>

        <form className="space-y-4" onSubmit={handleSubmit}>
          <div className="space-y-2">
            <Label htmlFor="task-title">Title</Label>
            <Input
              id="task-title"
              required
              value={form.title}
              onChange={(event) =>
                setForm((current) => ({ ...current, title: event.target.value }))
              }
            />
          </div>

          <div className="space-y-2">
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
              value={form.task_type}
              onChange={(event) =>
                setForm((current) => ({ ...current, task_type: event.target.value }))
              }
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label>State</Label>
              <Select
                value={form.state}
                onValueChange={(value) =>
                  setForm((current) => ({ ...current, state: value as TaskState }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select a state" />
                </SelectTrigger>
                <SelectContent>
                  {TASK_STATES.map((state) => (
                    <SelectItem key={state} value={state}>
                      {TASK_STATE_LABELS[state]}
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
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label>Success Mode</Label>
              <Select
                value={form.success_mode}
                onValueChange={(value) =>
                  setForm((current) => ({
                    ...current,
                    success_mode: value as SuccessMode,
                  }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select a success mode" />
                </SelectTrigger>
                <SelectContent>
                  {SUCCESS_MODES.map((mode) => (
                    <SelectItem key={mode} value={mode}>
                      {formatLabel(mode)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="task-execution-family">Execution Family</Label>
              <Input
                id="task-execution-family"
                value={form.assigned_execution_family}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    assigned_execution_family: event.target.value,
                  }))
                }
              />
            </div>
          </div>

          {createTask.error ? (
            <p className="text-sm text-destructive">
              {createTask.error instanceof Error
                ? createTask.error.message
                : "Failed to create task."}
            </p>
          ) : null}

          <DialogFooter>
            <Button type="submit" disabled={createTask.isPending || !form.title.trim()}>
              {createTask.isPending ? "Creating..." : "Create Task"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
