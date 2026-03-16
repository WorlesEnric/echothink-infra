"use client"

import { useEffect, useMemo, useState } from "react"
import { Loader2, Link2 } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Command,
  CommandEmpty,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command"
import { useEntitySearch } from "@/lib/hooks/use-entities"
import { useTask, useLinkEntity } from "@/lib/hooks/use-tasks"
import type { TaskEntityLinkResponse } from "@/lib/types/tasks"

type TaskEntitiesProps = {
  entities: TaskEntityLinkResponse[]
  taskId: string
}

function truncateUuid(value: string) {
  if (value.length <= 12) {
    return value
  }

  return `${value.slice(0, 8)}…${value.slice(-4)}`
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return "Unable to link entity."
}

export function TaskEntities({ entities, taskId }: TaskEntitiesProps) {
  const taskQuery = useTask(taskId)
  const linkEntity = useLinkEntity()
  const [query, setQuery] = useState("")
  const [debouncedQuery, setDebouncedQuery] = useState("")

  const workspaceId = taskQuery.data?.task.workspace_id ?? ""

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim())
    }, 300)

    return () => window.clearTimeout(timer)
  }, [query])

  const searchQuery = useEntitySearch(debouncedQuery, workspaceId)

  const linkedEntityIds = useMemo(
    () => new Set(entities.map((entity) => entity.entity_id)),
    [entities]
  )

  const searchResults = useMemo(
    () =>
      (searchQuery.data ?? []).filter((result) => !linkedEntityIds.has(result.entity.id)),
    [linkedEntityIds, searchQuery.data]
  )

  const handleLinkEntity = async (entityId: string) => {
    try {
      await linkEntity.mutateAsync({
        taskId,
        data: {
          entity_id: entityId,
        },
      })

      setQuery("")
      setDebouncedQuery("")
    } catch {}
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Entities</CardTitle>
        <CardDescription>Review linked entities and attach more context.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="space-y-3">
          <h3 className="text-sm font-medium text-muted-foreground">Linked Entities</h3>
          {entities.length > 0 ? (
            <div className="space-y-3">
              {entities.map((entity) => (
                <div
                  key={entity.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4"
                >
                  <div className="flex items-center gap-3">
                    <div className="rounded-md bg-muted p-2 text-muted-foreground">
                      <Link2 className="h-4 w-4" />
                    </div>
                    <div>
                      <p className="font-medium">{truncateUuid(entity.entity_id)}</p>
                      <p className="text-sm text-muted-foreground">Entity ID</p>
                    </div>
                  </div>
                  <Badge variant="outline">{entity.relationship}</Badge>
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">
              No entities linked yet.
            </div>
          )}
        </div>

        <div className="space-y-3">
          <h3 className="text-sm font-medium text-muted-foreground">Search and Link</h3>
          <Command className="rounded-lg border">
            <CommandInput
              placeholder="Search entities by name or summary..."
              value={query}
              onValueChange={setQuery}
            />
            <CommandList>
              {query.trim().length < 2 ? (
                <div className="px-4 py-6 text-sm text-muted-foreground">
                  Type at least 2 characters to search.
                </div>
              ) : null}

              {searchQuery.isLoading ? (
                <div className="flex items-center gap-2 px-4 py-6 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Searching entities...
                </div>
              ) : null}

              {query.trim().length >= 2 && !searchQuery.isLoading ? (
                <>
                  <CommandEmpty>No matching entities found.</CommandEmpty>
                  {searchResults.map((result) => (
                    <CommandItem
                      key={result.entity.id}
                      value={result.entity.id}
                      onSelect={() => handleLinkEntity(result.entity.id)}
                    >
                      <div className="flex w-full items-start justify-between gap-3">
                        <div className="space-y-1">
                          <p className="font-medium">{result.entity.canonical_name}</p>
                          <p className="text-xs text-muted-foreground">
                            {result.entity.canonical_summary || truncateUuid(result.entity.id)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant="outline">{result.entity.ontology_type}</Badge>
                          <Badge variant="secondary">{Math.round(result.score * 100)}%</Badge>
                        </div>
                      </div>
                    </CommandItem>
                  ))}
                </>
              ) : null}
            </CommandList>
          </Command>

          <p className="text-sm text-destructive">
            {linkEntity.error ? getErrorMessage(linkEntity.error) : ""}
          </p>
        </div>
      </CardContent>
    </Card>
  )
}
