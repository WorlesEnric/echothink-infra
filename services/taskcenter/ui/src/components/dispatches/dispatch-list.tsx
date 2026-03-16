"use client";

import Link from "next/link";

import { DispatchStatusBadge } from "@/components/dispatches/dispatch-status-badge";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { DispatchResponse } from "@/lib/types/dispatches";

function truncateMiddle(value: string, start = 8, end = 4) {
  if (value.length <= start + end + 1) {
    return value;
  }

  return `${value.slice(0, start)}...${value.slice(-end)}`;
}

function formatDateTime(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString();
}

function formatTargetLabel(target: string) {
  return target
    .replace(/[_-]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function DispatchList({ dispatches }: { dispatches: DispatchResponse[] }) {
  return (
    <div className="rounded-md border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>ID</TableHead>
            <TableHead>Task ID</TableHead>
            <TableHead>Target</TableHead>
            <TableHead>State</TableHead>
            <TableHead>Execution Family</TableHead>
            <TableHead>Created</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {dispatches.length > 0 ? (
            dispatches.map((dispatch) => (
              <TableRow key={dispatch.id}>
                <TableCell>
                  <Link
                    href={`/dispatches/${dispatch.id}`}
                    className="font-mono text-sm text-primary hover:underline"
                  >
                    {truncateMiddle(dispatch.id)}
                  </Link>
                </TableCell>
                <TableCell>
                  <Link
                    href={`/tasks/${dispatch.task_id}`}
                    className="font-mono text-sm text-primary hover:underline"
                  >
                    {truncateMiddle(dispatch.task_id)}
                  </Link>
                </TableCell>
                <TableCell>
                  <Badge variant="outline">{formatTargetLabel(dispatch.target)}</Badge>
                </TableCell>
                <TableCell>
                  <DispatchStatusBadge state={dispatch.state} />
                </TableCell>
                <TableCell>{dispatch.execution_family ?? "-"}</TableCell>
                <TableCell className="text-muted-foreground">
                  {formatDateTime(dispatch.created_at)}
                </TableCell>
              </TableRow>
            ))
          ) : (
            <TableRow>
              <TableCell colSpan={6} className="h-32 text-center text-muted-foreground">
                No dispatches yet.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </div>
  );
}
