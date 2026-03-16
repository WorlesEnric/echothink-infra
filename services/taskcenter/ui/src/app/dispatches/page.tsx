"use client";

import { DispatchList } from "@/components/dispatches/dispatch-list";

export default function DispatchesPage() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">Dispatches</h1>
        <p className="text-muted-foreground">
          Dispatch monitoring shows execution requests sent to ClawCluster, n8n,
          Hatchet, and human operators.
        </p>
      </div>

      <div className="rounded-lg border border-dashed bg-muted/20 p-4 text-sm text-muted-foreground">
        Dispatches will appear here as tasks are dispatched for execution.
      </div>

      <DispatchList dispatches={[]} />
    </div>
  );
}
