"use client"

import * as React from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { useAddAlias, useEntity } from "@/lib/hooks/use-entities"
import { ONTOLOGY_TYPE_LABELS } from "@/lib/types/enums"

type EntityDetailPanelProps = {
  entityId: string
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error && error.message) {
    return error.message
  }

  return "Something went wrong."
}

export function EntityDetailPanel({ entityId }: EntityDetailPanelProps) {
  const { data, error, isPending } = useEntity(entityId)
  const addAliasMutation = useAddAlias()

  const [aliasType, setAliasType] = React.useState("")
  const [aliasValue, setAliasValue] = React.useState("")
  const [sourceComponent, setSourceComponent] = React.useState("")
  const [isPrimary, setIsPrimary] = React.useState(false)

  const resetAliasForm = React.useCallback(() => {
    setAliasType("")
    setAliasValue("")
    setSourceComponent("")
    setIsPrimary(false)
  }, [])

  const handleAddAlias = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!aliasType.trim() || !aliasValue.trim()) {
      return
    }

    try {
      await addAliasMutation.mutateAsync({
        entityId,
        data: {
          alias_type: aliasType.trim(),
          alias_value: aliasValue.trim(),
          source_component: sourceComponent.trim() || undefined,
          is_primary: isPrimary,
        },
      })

      resetAliasForm()
    } catch {
      return
    }
  }

  if (isPending) {
    return (
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <Skeleton className="h-8 w-52" />
          </CardHeader>
          <CardContent className="space-y-4">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-4/5" />
            <Skeleton className="h-32 w-full" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <Skeleton className="h-6 w-36" />
          </CardHeader>
          <CardContent className="space-y-3">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </CardContent>
        </Card>
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-dashed p-10 text-center text-sm text-muted-foreground">
        {getErrorMessage(error)}
      </div>
    )
  }

  const { aliases, entity } = data

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="space-y-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle>{entity.canonical_name}</CardTitle>
              <p className="mt-1 break-all text-sm text-muted-foreground">{entity.id}</p>
            </div>
            <Badge variant="secondary">{ONTOLOGY_TYPE_LABELS[entity.ontology_type]}</Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-6">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Canonical Name
              </p>
              <p className="text-sm">{entity.canonical_name}</p>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Ontology Type
              </p>
              <p className="text-sm">{ONTOLOGY_TYPE_LABELS[entity.ontology_type]}</p>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Status
              </p>
              <p className="text-sm">{entity.status}</p>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Workspace ID
              </p>
              <p className="break-all font-mono text-sm">{entity.workspace_id}</p>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Created At
              </p>
              <p className="text-sm">{formatDate(entity.created_at)}</p>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Updated At
              </p>
              <p className="text-sm">{formatDate(entity.updated_at)}</p>
            </div>
            <div className="space-y-1 md:col-span-2">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Canonical Summary
              </p>
              <p className="text-sm text-muted-foreground">
                {entity.canonical_summary || "No summary provided."}
              </p>
            </div>
            <div className="space-y-1 md:col-span-2">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Metadata JSON
              </p>
              <pre className="overflow-x-auto rounded-md bg-muted p-4 text-xs">
                {JSON.stringify(entity.metadata_json, null, 2)}
              </pre>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Aliases</CardTitle>
        </CardHeader>
        <CardContent>
          {aliases.length > 0 ? (
            <div className="space-y-3">
              {aliases.map((alias) => (
                <div key={alias.id} className="rounded-md border p-4">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="outline">{alias.alias_type}</Badge>
                        {alias.is_primary ? <Badge>Primary</Badge> : null}
                      </div>
                      <p className="text-sm font-medium">{alias.alias_value}</p>
                      <div className="text-xs text-muted-foreground">
                        <span>
                          Source: {alias.source_component || "Not provided"}
                        </span>
                        <span className="ml-4">Created {formatDate(alias.created_at)}</span>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No aliases added yet.</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Add alias</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleAddAlias} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="alias-type">Alias type</Label>
                <Input
                  id="alias-type"
                  value={aliasType}
                  onChange={(event) => setAliasType(event.target.value)}
                  placeholder="slug"
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="alias-value">Alias value</Label>
                <Input
                  id="alias-value"
                  value={aliasValue}
                  onChange={(event) => setAliasValue(event.target.value)}
                  placeholder="acme-onboarding"
                  required
                />
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="source-component">Source component</Label>
              <Input
                id="source-component"
                value={sourceComponent}
                onChange={(event) => setSourceComponent(event.target.value)}
                placeholder="Optional source component"
              />
            </div>

            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={isPrimary}
                onChange={(event) => setIsPrimary(event.target.checked)}
                className="h-4 w-4 rounded border-input text-primary focus:ring-ring"
              />
              Mark as primary alias
            </label>

            {addAliasMutation.error ? (
              <p className="text-sm text-destructive">
                {getErrorMessage(addAliasMutation.error)}
              </p>
            ) : null}

            <Button
              type="submit"
              disabled={
                addAliasMutation.isPending || !aliasType.trim() || !aliasValue.trim()
              }
            >
              {addAliasMutation.isPending ? "Adding alias..." : "Add Alias"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
