"use client"

import Link from "next/link"

import { EntityDetailPanel } from "@/components/entities/entity-detail-panel"

type EntityDetailPageProps = {
  params: {
    entityId: string
  }
}

export default function EntityDetailPage({ params }: EntityDetailPageProps) {
  return (
    <div className="space-y-6">
      <Link href="/entities" className="text-sm font-medium text-primary hover:underline">
        ← Back to entities
      </Link>
      <EntityDetailPanel entityId={params.entityId} />
    </div>
  )
}
