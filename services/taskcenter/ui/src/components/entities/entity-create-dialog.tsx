"use client"

import * as React from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useCreateEntity } from "@/lib/hooks/use-entities"
import { useWorkspace } from "@/lib/hooks/use-workspace"
import { ONTOLOGY_TYPES, ONTOLOGY_TYPE_LABELS, type OntologyType } from "@/lib/types/enums"

function getErrorMessage(error: unknown) {
  if (error instanceof Error && error.message) {
    return error.message
  }

  return "Unable to create entity."
}

export function EntityCreateDialog() {
  const { workspaceId } = useWorkspace()
  const createEntityMutation = useCreateEntity()

  const [open, setOpen] = React.useState(false)
  const [canonicalName, setCanonicalName] = React.useState("")
  const [ontologyType, setOntologyType] = React.useState<OntologyType | undefined>()
  const [canonicalSummary, setCanonicalSummary] = React.useState("")
  const [status, setStatus] = React.useState("active")

  const resetForm = React.useCallback(() => {
    setCanonicalName("")
    setOntologyType(undefined)
    setCanonicalSummary("")
    setStatus("active")
  }, [])

  const handleOpenChange = (nextOpen: boolean) => {
    setOpen(nextOpen)

    if (!nextOpen) {
      resetForm()
    }
  }

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!canonicalName.trim() || !ontologyType) {
      return
    }

    try {
      await createEntityMutation.mutateAsync({
        workspace_id: workspaceId,
        canonical_name: canonicalName.trim(),
        ontology_type: ontologyType,
        canonical_summary: canonicalSummary.trim() || undefined,
        status: status.trim() || "active",
      })

      handleOpenChange(false)
    } catch {
      return
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button type="button">Create Entity</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Create entity</DialogTitle>
          <DialogDescription>
            Add a new entity to the current workspace.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="entity-canonical-name">Canonical name</Label>
            <Input
              id="entity-canonical-name"
              value={canonicalName}
              onChange={(event) => setCanonicalName(event.target.value)}
              placeholder="Acme onboarding workflow"
              required
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="entity-ontology-type">Ontology type</Label>
            <Select
              value={ontologyType}
              onValueChange={(value) => setOntologyType(value as OntologyType)}
            >
              <SelectTrigger id="entity-ontology-type">
                <SelectValue placeholder="Select an ontology type" />
              </SelectTrigger>
              <SelectContent>
                {ONTOLOGY_TYPES.map((type) => (
                  <SelectItem key={type} value={type}>
                    {ONTOLOGY_TYPE_LABELS[type]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <Label htmlFor="entity-summary">Canonical summary</Label>
            <Textarea
              id="entity-summary"
              value={canonicalSummary}
              onChange={(event) => setCanonicalSummary(event.target.value)}
              placeholder="Optional summary describing the entity"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="entity-status">Status</Label>
            <Input
              id="entity-status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
              placeholder="active"
            />
          </div>

          {createEntityMutation.error ? (
            <p className="text-sm text-destructive">
              {getErrorMessage(createEntityMutation.error)}
            </p>
          ) : null}

          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button
              type="submit"
              disabled={
                createEntityMutation.isPending || !canonicalName.trim() || !ontologyType
              }
            >
              {createEntityMutation.isPending ? "Creating..." : "Create Entity"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
