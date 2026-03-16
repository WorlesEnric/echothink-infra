"use client"

import { type FormEvent, useEffect, useMemo, useState } from "react"

import { Badge } from "@/components/ui/badge"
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
import {
  useAddAcceptanceResult,
  useAddAcceptanceSpec,
  useTask,
} from "@/lib/hooks/use-tasks"
import { ACCEPTANCE_CHECK_TYPES, type AcceptanceCheckType } from "@/lib/types/enums"
import type {
  AcceptanceResultResponse,
  AcceptanceSpecResponse,
  TaskDetailResponse,
} from "@/lib/types/tasks"

type TaskAcceptanceProps = {
  taskId: string
}

type TaskDetailWithAcceptance = TaskDetailResponse & {
  acceptance_specs?: AcceptanceSpecResponse[]
  acceptance_results?: AcceptanceResultResponse[]
  acceptanceSpecs?: AcceptanceSpecResponse[]
  acceptanceResults?: AcceptanceResultResponse[]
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

function getErrorMessage(error: unknown, fallback: string) {
  if (error instanceof Error) {
    return error.message
  }

  return fallback
}

export function TaskAcceptance({ taskId }: TaskAcceptanceProps) {
  const taskQuery = useTask(taskId)
  const addAcceptanceSpec = useAddAcceptanceSpec()
  const addAcceptanceResult = useAddAcceptanceResult()
  const [specType, setSpecType] = useState<AcceptanceCheckType>(ACCEPTANCE_CHECK_TYPES[0])
  const [specName, setSpecName] = useState("")
  const [specRequired, setSpecRequired] = useState(true)
  const [resultSpecId, setResultSpecId] = useState("")
  const [resultPassed, setResultPassed] = useState(true)
  const [resultNotes, setResultNotes] = useState("")

  const acceptanceDetail = taskQuery.data as TaskDetailWithAcceptance | undefined

  const specs = useMemo(
    () =>
      [...(acceptanceDetail?.acceptance_specs ?? acceptanceDetail?.acceptanceSpecs ?? [])].sort(
        (left, right) => left.ordinal - right.ordinal || left.created_at.localeCompare(right.created_at)
      ),
    [acceptanceDetail]
  )

  const results = useMemo(
    () =>
      [...(acceptanceDetail?.acceptance_results ?? acceptanceDetail?.acceptanceResults ?? [])].sort(
        (left, right) => right.evaluated_at.localeCompare(left.evaluated_at)
      ),
    [acceptanceDetail]
  )

  useEffect(() => {
    if (!resultSpecId && specs.length > 0) {
      setResultSpecId(specs[0].id)
    }
  }, [resultSpecId, specs])

  const handleAddSpec = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    try {
      await addAcceptanceSpec.mutateAsync({
        taskId,
        data: {
          check_type: specType,
          check_name: specName.trim(),
          required: specRequired,
        },
      })

      setSpecName("")
      setSpecRequired(true)
      setSpecType(ACCEPTANCE_CHECK_TYPES[0])
    } catch {}
  }

  const handleAddResult = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    try {
      await addAcceptanceResult.mutateAsync({
        taskId,
        data: {
          spec_id: resultSpecId,
          passed: resultPassed,
          result_data_json: resultNotes.trim() ? { notes: resultNotes.trim() } : undefined,
        },
      })

      setResultPassed(true)
      setResultNotes("")
    } catch {}
  }

  if (taskQuery.isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Acceptance</CardTitle>
          <CardDescription>Loading acceptance criteria...</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  if (taskQuery.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Acceptance</CardTitle>
          <CardDescription>Acceptance details unavailable.</CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-destructive">
            {getErrorMessage(taskQuery.error, "Unable to load acceptance details.")}
          </p>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Acceptance</CardTitle>
        <CardDescription>Define checks and capture evaluation outcomes.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-8">
        <div className="space-y-4">
          {specs.length > 0 ? (
            specs.map((spec) => {
              const specResults = results.filter((result) => result.spec_id === spec.id)

              return (
                <div key={spec.id} className="rounded-lg border p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="outline">{spec.check_type}</Badge>
                        <Badge variant={spec.required ? "default" : "secondary"}>
                          {spec.required ? "Required" : "Optional"}
                        </Badge>
                      </div>
                      <h3 className="font-medium">{spec.check_name}</h3>
                    </div>
                    <span className="text-xs text-muted-foreground">Ordinal {spec.ordinal}</span>
                  </div>

                  <div className="mt-4 space-y-3 border-t pt-4">
                    {specResults.length > 0 ? (
                      specResults.map((result) => {
                        const notes = result.result_data_json.notes
                        const resultLabel = result.passed === null ? "Pending" : result.passed ? "Passed" : "Failed"
                        const resultClassName =
                          result.passed === null
                            ? "bg-slate-500 text-white"
                            : result.passed
                              ? "bg-green-600 text-white"
                              : "bg-red-600 text-white"

                        return (
                          <div key={result.id} className="rounded-md bg-muted/50 p-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <Badge className={resultClassName}>{resultLabel}</Badge>
                              <span className="text-xs text-muted-foreground">
                                {formatTimestamp(result.evaluated_at)}
                              </span>
                            </div>
                            {typeof notes === "string" && notes ? (
                              <p className="mt-2 text-sm text-muted-foreground">{notes}</p>
                            ) : null}
                          </div>
                        )
                      })
                    ) : (
                      <p className="text-sm text-muted-foreground">No results recorded yet.</p>
                    )}
                  </div>
                </div>
              )
            })
          ) : (
            <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
              No acceptance specs yet. Add the first one below.
            </div>
          )}
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <form className="space-y-4 rounded-lg border p-4" onSubmit={handleAddSpec}>
            <div className="space-y-1">
              <h3 className="font-medium">Add Acceptance Spec</h3>
              <p className="text-sm text-muted-foreground">
                Define the checks this task needs to satisfy.
              </p>
            </div>

            <div className="space-y-2">
              <Label>Check Type</Label>
              <Select
                value={specType}
                onValueChange={(value: AcceptanceCheckType) => setSpecType(value)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select check type" />
                </SelectTrigger>
                <SelectContent>
                  {ACCEPTANCE_CHECK_TYPES.map((checkType) => (
                    <SelectItem key={checkType} value={checkType}>
                      {checkType}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="acceptance-check-name">Check Name</Label>
              <Input
                id="acceptance-check-name"
                required
                value={specName}
                onChange={(event) => setSpecName(event.target.value)}
                placeholder="End-to-end regression suite"
              />
            </div>

            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                checked={specRequired}
                className="h-4 w-4 rounded border-input"
                type="checkbox"
                onChange={(event) => setSpecRequired(event.target.checked)}
              />
              Required
            </label>

            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-destructive">
                {addAcceptanceSpec.error
                  ? getErrorMessage(addAcceptanceSpec.error, "Unable to add spec.")
                  : ""}
              </p>
              <Button disabled={addAcceptanceSpec.isPending || !specName.trim()} type="submit">
                {addAcceptanceSpec.isPending ? "Adding..." : "Add Spec"}
              </Button>
            </div>
          </form>

          <form className="space-y-4 rounded-lg border p-4" onSubmit={handleAddResult}>
            <div className="space-y-1">
              <h3 className="font-medium">Add Acceptance Result</h3>
              <p className="text-sm text-muted-foreground">
                Record the outcome of a spec evaluation.
              </p>
            </div>

            <div className="space-y-2">
              <Label>Spec</Label>
              <Select disabled={specs.length === 0} value={resultSpecId} onValueChange={setResultSpecId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select a spec" />
                </SelectTrigger>
                <SelectContent>
                  {specs.map((spec) => (
                    <SelectItem key={spec.id} value={spec.id}>
                      {spec.check_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                checked={resultPassed}
                className="h-4 w-4 rounded border-input"
                type="checkbox"
                onChange={(event) => setResultPassed(event.target.checked)}
              />
              Passed
            </label>

            <div className="space-y-2">
              <Label htmlFor="acceptance-result-notes">Result Notes</Label>
              <Textarea
                id="acceptance-result-notes"
                value={resultNotes}
                onChange={(event) => setResultNotes(event.target.value)}
                placeholder="Attach notes, context, or manual review observations..."
              />
            </div>

            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-destructive">
                {addAcceptanceResult.error
                  ? getErrorMessage(addAcceptanceResult.error, "Unable to add result.")
                  : ""}
              </p>
              <Button
                disabled={addAcceptanceResult.isPending || !resultSpecId}
                type="submit"
              >
                {addAcceptanceResult.isPending ? "Adding..." : "Add Result"}
              </Button>
            </div>
          </form>
        </div>
      </CardContent>
    </Card>
  )
}
