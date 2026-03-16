"use client"

import Link from "next/link"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ONTOLOGY_TYPE_LABELS } from "@/lib/types/enums"
import type { EntityResponse } from "@/lib/types/entities"

type EntityCardProps = {
  entity: EntityResponse
}

function truncateText(value: string | null, maxLength: number) {
  if (!value) {
    return "No summary provided."
  }

  if (value.length <= maxLength) {
    return value
  }

  return `${value.slice(0, maxLength - 1)}…`
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))
}

export function EntityCard({ entity }: EntityCardProps) {
  return (
    <Card className="h-full">
      <CardHeader className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <CardTitle className="text-lg leading-6">
              <Link
                href={`/entities/${entity.id}`}
                className="truncate hover:underline"
                title={entity.canonical_name}
              >
                {entity.canonical_name}
              </Link>
            </CardTitle>
            <p className="text-xs text-muted-foreground">Status: {entity.status}</p>
          </div>
          <Badge variant="secondary" className="shrink-0">
            {ONTOLOGY_TYPE_LABELS[entity.ontology_type]}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          {truncateText(entity.canonical_summary, 100)}
        </p>
        <p className="text-xs text-muted-foreground">
          Created {formatDate(entity.created_at)}
        </p>
      </CardContent>
    </Card>
  )
}
