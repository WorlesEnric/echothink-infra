"use client"

import { type FormEvent, useState } from "react"
import { Send } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useAddMessage } from "@/lib/hooks/use-tasks"

type TaskMessageInputProps = {
  taskId: string
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return "Unable to send message."
}

export function TaskMessageInput({ taskId }: TaskMessageInputProps) {
  const addMessage = useAddMessage()
  const [messageType, setMessageType] = useState("comment")
  const [content, setContent] = useState("")

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    try {
      await addMessage.mutateAsync({
        taskId,
        data: {
          message_type: messageType.trim() || "comment",
          content: content.trim(),
        },
      })

      setMessageType("comment")
      setContent("")
    } catch {}
  }

  return (
    <form className="space-y-4 border-t pt-4" onSubmit={handleSubmit}>
      <div className="grid gap-4 md:grid-cols-[220px_1fr]">
        <div className="space-y-2">
          <Label htmlFor="task-message-type">Message Type</Label>
          <Input
            id="task-message-type"
            value={messageType}
            onChange={(event) => setMessageType(event.target.value)}
            placeholder="comment"
          />
        </div>

        <div className="space-y-2">
          <Label htmlFor="task-message-content">Message</Label>
          <Textarea
            id="task-message-content"
            required
            value={content}
            onChange={(event) => setContent(event.target.value)}
            placeholder="Add context, decisions, or follow-ups..."
          />
        </div>
      </div>

      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-destructive">
          {addMessage.error ? getErrorMessage(addMessage.error) : ""}
        </p>
        <Button disabled={addMessage.isPending || !content.trim()} type="submit">
          <Send className="h-4 w-4" />
          {addMessage.isPending ? "Sending..." : "Send"}
        </Button>
      </div>
    </form>
  )
}
