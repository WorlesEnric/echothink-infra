"use client"

import * as React from "react"

import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useEntitySearch } from "@/lib/hooks/use-entities"
import { ONTOLOGY_TYPES, ONTOLOGY_TYPE_LABELS, type OntologyType } from "@/lib/types/enums"
import type { EntityResponse } from "@/lib/types/entities"
import { cn } from "@/lib/utils"

type EntitySearchProps = {
  workspaceId: string
  onSelect?: (entity: EntityResponse) => void
}

export function EntitySearch({ workspaceId, onSelect }: EntitySearchProps) {
  const [query, setQuery] = React.useState("")
  const [debouncedQuery, setDebouncedQuery] = React.useState("")
  const [ontologyType, setOntologyType] = React.useState<OntologyType | "all">("all")
  const [isFocused, setIsFocused] = React.useState(false)

  React.useEffect(() => {
    const timeout = setTimeout(() => {
      setDebouncedQuery(query.trim())
    }, 300)

    return () => clearTimeout(timeout)
  }, [query])

  const selectedOntologyType = ontologyType === "all" ? undefined : ontologyType
  const { data, isPending } = useEntitySearch(
    debouncedQuery,
    workspaceId,
    selectedOntologyType,
  )

  const results = data ?? []
  const showDropdown = isFocused && query.trim().length >= 2
  const isDebouncing = query.trim() !== debouncedQuery

  const handleSelect = (entity: EntityResponse) => {
    setQuery(entity.canonical_name)
    setIsFocused(false)
    onSelect?.(entity)
  }

  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
      <div className="relative flex-1">
        <Input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onFocus={() => setIsFocused(true)}
          onBlur={() => {
            window.setTimeout(() => {
              setIsFocused(false)
            }, 150)
          }}
          placeholder="Search entities by name or alias"
        />

        {showDropdown ? (
          <div className="absolute top-full z-50 mt-2 w-full rounded-md border bg-popover shadow-md">
            <div className="max-h-80 overflow-y-auto py-1">
              {isDebouncing || isPending ? (
                <div className="px-3 py-2 text-sm text-muted-foreground">
                  Searching entities...
                </div>
              ) : results.length > 0 ? (
                results.map((result) => (
                  <button
                    key={result.entity.id}
                    type="button"
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => handleSelect(result.entity)}
                    className={cn(
                      "flex w-full items-start justify-between gap-3 px-3 py-2 text-left",
                      "hover:bg-accent hover:text-accent-foreground",
                    )}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="truncate text-sm font-medium">
                        {result.entity.canonical_name}
                      </div>
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        <Badge variant="outline">
                          {ONTOLOGY_TYPE_LABELS[result.entity.ontology_type]}
                        </Badge>
                        <span>Match: {result.matched_field}</span>
                      </div>
                    </div>
                    <div className="shrink-0 text-xs text-muted-foreground">
                      {result.score.toFixed(3)}
                    </div>
                  </button>
                ))
              ) : (
                <div className="px-3 py-2 text-sm text-muted-foreground">
                  No entities matched your search.
                </div>
              )}
            </div>
          </div>
        ) : null}
      </div>

      <Select
        value={ontologyType}
        onValueChange={(value) => setOntologyType(value as OntologyType | "all")}
      >
        <SelectTrigger className="w-full sm:w-[180px]">
          <SelectValue placeholder="All types" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">All Types</SelectItem>
          {ONTOLOGY_TYPES.map((type) => (
            <SelectItem key={type} value={type}>
              {ONTOLOGY_TYPE_LABELS[type]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}
