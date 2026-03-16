"use client";

import { Pencil } from "lucide-react";

import { ActorFormDialog } from "@/components/actors/actor-form-dialog";
import { ActorKindBadge } from "@/components/actors/actor-kind-badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { ActorResponse } from "@/lib/types/actors";

function formatDateTime(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString();
}

export function ActorList({ actors }: { actors: ActorResponse[] }) {
  return (
    <div className="rounded-md border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Display Name</TableHead>
            <TableHead>Kind</TableHead>
            <TableHead>External ID</TableHead>
            <TableHead>Email</TableHead>
            <TableHead>Created</TableHead>
            <TableHead className="w-[96px] text-right">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {actors.length > 0 ? (
            actors.map((actor) => (
              <TableRow key={actor.id}>
                <TableCell className="font-medium">{actor.display_name}</TableCell>
                <TableCell>
                  <ActorKindBadge kind={actor.actor_kind} />
                </TableCell>
                <TableCell className="font-mono text-sm">
                  {actor.external_id ?? "-"}
                </TableCell>
                <TableCell>{actor.email ?? "-"}</TableCell>
                <TableCell className="text-muted-foreground">
                  {formatDateTime(actor.created_at)}
                </TableCell>
                <TableCell className="text-right">
                  <ActorFormDialog
                    actor={actor}
                    trigger={
                      <Button type="button" variant="ghost" size="sm">
                        <Pencil className="h-4 w-4" />
                        Edit
                      </Button>
                    }
                  />
                </TableCell>
              </TableRow>
            ))
          ) : (
            <TableRow>
              <TableCell colSpan={6} className="h-32 text-center text-muted-foreground">
                No actors found.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </div>
  );
}
