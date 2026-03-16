"use client"

import { EntityCard } from "@/components/entities/entity-card"
import type { EntityResponse } from "@/lib/types/entities"

type EntityListProps = {
  entities: EntityResponse[]
}

export function EntityList({ entities }: EntityListProps) {
  if (entities.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-10 text-center text-sm text-muted-foreground">
        No entities found.
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
      {entities.map((entity) => (
        <EntityCard key={entity.id} entity={entity} />
      ))}
    </div>
  )
}
