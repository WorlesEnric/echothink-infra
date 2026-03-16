"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useCreateActor, useUpdateActor } from "@/lib/hooks/use-actors";
import { useWorkspace } from "@/lib/hooks/use-workspace";
import type { ActorResponse } from "@/lib/types/actors";
import { ACTOR_KINDS, type ActorKind } from "@/lib/types/enums";

type ActorFormDialogProps = {
  actor?: ActorResponse;
  trigger?: React.ReactNode;
};

type ActorFormValues = {
  display_name: string;
  actor_kind: ActorKind;
  external_id: string;
  email: string;
};

function getDefaultValues(actor?: ActorResponse): ActorFormValues {
  return {
    display_name: actor?.display_name ?? "",
    actor_kind: actor?.actor_kind ?? ACTOR_KINDS[0],
    external_id: actor?.external_id ?? "",
    email: actor?.email ?? "",
  };
}

function formatKindLabel(kind: string) {
  return kind
    .replace(/[_-]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function getErrorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function ActorFormDialog({ actor, trigger }: ActorFormDialogProps) {
  const { workspaceId } = useWorkspace();
  const createActorMutation = useCreateActor();
  const updateActorMutation = useUpdateActor();
  const [open, setOpen] = React.useState(false);
  const [values, setValues] = React.useState<ActorFormValues>(() => getDefaultValues(actor));

  const isEditMode = Boolean(actor);
  const isPending = createActorMutation.isPending || updateActorMutation.isPending;
  const activeError = isEditMode ? updateActorMutation.error : createActorMutation.error;

  React.useEffect(() => {
    if (open) {
      setValues(getDefaultValues(actor));
    }
  }, [actor, open]);

  const handleChange = React.useCallback(
    (field: keyof ActorFormValues, value: string) => {
      setValues((currentValues) => ({
        ...currentValues,
        [field]: value,
      }));
    },
    [],
  );

  const handleSubmit = React.useCallback(
    async (event: React.FormEvent<HTMLFormElement>) => {
      event.preventDefault();

      const displayName = values.display_name.trim();
      const externalId = values.external_id.trim();
      const email = values.email.trim();

      if (!displayName) {
        return;
      }

      const payload = {
        workspace_id: workspaceId,
        display_name: displayName,
        actor_kind: values.actor_kind,
        external_id: externalId || null,
        email: email || null,
      };

      if (actor) {
        await updateActorMutation.mutateAsync({
          actorId: actor.id,
          data: payload,
        });
      } else {
        await createActorMutation.mutateAsync(payload);
      }

      setOpen(false);
    },
    [actor, createActorMutation, updateActorMutation, values, workspaceId],
  );

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger ?? (
          <Button type="button">{isEditMode ? "Edit Actor" : "New Actor"}</Button>
        )}
      </DialogTrigger>

      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEditMode ? "Edit Actor" : "Create Actor"}</DialogTitle>
          <DialogDescription>
            {isEditMode
              ? "Update actor identity details for this workspace."
              : "Add a new actor for this workspace."}
          </DialogDescription>
        </DialogHeader>

        <form className="space-y-4" onSubmit={handleSubmit}>
          <div className="space-y-2">
            <Label htmlFor="display_name">Display Name</Label>
            <Input
              id="display_name"
              value={values.display_name}
              onChange={(event) => handleChange("display_name", event.target.value)}
              placeholder="Jane Smith"
              required
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="actor_kind">Actor Kind</Label>
            <Select
              value={values.actor_kind}
              onValueChange={(value) => handleChange("actor_kind", value)}
            >
              <SelectTrigger id="actor_kind">
                <SelectValue placeholder="Select actor kind" />
              </SelectTrigger>
              <SelectContent>
                {ACTOR_KINDS.map((kind) => (
                  <SelectItem key={kind} value={kind}>
                    {formatKindLabel(kind)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <Label htmlFor="external_id">External ID</Label>
            <Input
              id="external_id"
              value={values.external_id}
              onChange={(event) => handleChange("external_id", event.target.value)}
              placeholder="Optional external system identifier"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              value={values.email}
              onChange={(event) => handleChange("email", event.target.value)}
              placeholder="name@example.com"
            />
          </div>

          {activeError ? (
            <p className="text-sm text-destructive">{getErrorMessage(activeError)}</p>
          ) : null}

          <DialogFooter>
            <Button type="submit" disabled={isPending || !values.display_name.trim()}>
              {isPending
                ? isEditMode
                  ? "Saving..."
                  : "Creating..."
                : isEditMode
                  ? "Save Changes"
                  : "Create Actor"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
