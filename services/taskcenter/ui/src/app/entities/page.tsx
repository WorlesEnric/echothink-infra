"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { EntityCreateDialog } from "@/components/entities/entity-create-dialog"
import { EntityList } from "@/components/entities/entity-list"
import { EntitySearch } from "@/components/entities/entity-search"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useEntities } from "@/lib/hooks/use-entities"
import { useWorkspace } from "@/lib/hooks/use-workspace"
import { ONTOLOGY_TYPES, ONTOLOGY_TYPE_LABELS, type OntologyType } from "@/lib/types/enums"

export default function EntitiesPage() {
  const router = useRouter()
  const { workspaceId } = useWorkspace()
  const [ontologyType, setOntologyType] = React.useState<OntologyType | "all">("all")

  const selectedOntologyType = ontologyType === "all" ? undefined : ontologyType
  const { data, error, isPending } = useEntities(workspaceId, selectedOntologyType)

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="w-full xl:max-w-3xl">
          <EntitySearch
            workspaceId={workspaceId}
            onSelect={(entity) => router.push(`/entities/${entity.id}`)}
          />
        </div>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
          <Select
            value={ontologyType}
            onValueChange={(value) => setOntologyType(value as OntologyType | "all")}
          >
            <SelectTrigger className="w-full sm:w-[200px]">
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

          <EntityCreateDialog />
        </div>
      </div>

      {isPending ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="rounded-lg border p-6">
              <Skeleton className="h-6 w-2/3" />
              <Skeleton className="mt-3 h-4 w-1/3" />
              <Skeleton className="mt-6 h-4 w-full" />
              <Skeleton className="mt-2 h-4 w-5/6" />
            </div>
          ))}
        </div>
      ) : error ? (
        <div className="rounded-lg border border-dashed p-10 text-center text-sm text-muted-foreground">
          Unable to load entities right now.
        </div>
      ) : (
        <EntityList entities={data ?? []} />
      )}
    </div>
  )
}
