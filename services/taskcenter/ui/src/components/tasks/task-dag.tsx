"use client"

import { useMemo } from "react"
import { useRouter } from "next/navigation"
import dagre from "dagre"
import ReactFlow, {
  Background,
  Controls,
  Handle,
  MiniMap,
  type Edge,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlowProvider,
} from "reactflow"
import "reactflow/dist/style.css"

import { TaskStateBadge } from "@/components/tasks/task-state-badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useTaskDag } from "@/lib/hooks/use-tasks"
import type { TaskDagResponse, TaskResponse } from "@/lib/types/tasks"

type TaskDagProps = {
  taskId: string
}

type TaskNodeData = {
  task: TaskResponse
}

const DAG_NODE_WIDTH = 320
const DAG_NODE_HEIGHT = 140

function truncateText(value: string | null, maxLength: number) {
  if (!value) {
    return "No objective provided."
  }

  if (value.length <= maxLength) {
    return value
  }

  return `${value.slice(0, maxLength - 1)}…`
}

function TaskDagNode({ data }: NodeProps<TaskNodeData>) {
  const router = useRouter()

  return (
    <div
      className="w-80 cursor-pointer rounded-xl border bg-background p-4 shadow-sm transition-shadow hover:shadow-md"
      onClick={() => router.push(`/tasks/${data.task.id}`)}
      role="button"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          router.push(`/tasks/${data.task.id}`)
        }
      }}
    >
      <Handle position={Position.Top} type="target" />
      <Handle position={Position.Bottom} type="source" />

      <div className="space-y-3">
        <div className="space-y-2">
          <h3 className="font-semibold leading-tight">{data.task.title}</h3>
          <TaskStateBadge state={data.task.state} />
        </div>
        <p className="text-sm leading-6 text-muted-foreground">
          {truncateText(data.task.objective, 120)}
        </p>
      </div>
    </div>
  )
}

function getLayoutedElements(data: TaskDagResponse) {
  const graph = new dagre.graphlib.Graph()

  graph.setDefaultEdgeLabel(() => ({}))
  graph.setGraph({
    rankdir: "TB",
    ranksep: 64,
    nodesep: 32,
    marginx: 24,
    marginy: 24,
  })

  data.nodes.forEach((node) => {
    graph.setNode(node.id, { width: DAG_NODE_WIDTH, height: DAG_NODE_HEIGHT })
  })

  data.edges.forEach((edge) => {
    graph.setEdge(edge.source_task_id, edge.target_task_id)
  })

  dagre.layout(graph)

  const nodes: Node<TaskNodeData>[] = data.nodes.map((task) => {
    const position = graph.node(task.id)

    return {
      id: task.id,
      type: "taskNode",
      data: { task },
      position: {
        x: position.x - DAG_NODE_WIDTH / 2,
        y: position.y - DAG_NODE_HEIGHT / 2,
      },
      sourcePosition: Position.Bottom,
      targetPosition: Position.Top,
    }
  })

  const edges: Edge[] = data.edges.map((edge) => ({
    id: edge.id,
    source: edge.source_task_id,
    target: edge.target_task_id,
    label: edge.edge_kind,
    type: "smoothstep",
    markerEnd: {
      type: MarkerType.ArrowClosed,
    },
  }))

  return { nodes, edges }
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return "Unable to load task DAG."
}

function TaskDagCanvas({ taskId }: TaskDagProps) {
  const dagQuery = useTaskDag(taskId)
  const nodeTypes = useMemo(() => ({ taskNode: TaskDagNode }), [])

  const flowData = useMemo(() => {
    if (!dagQuery.data) {
      return { nodes: [], edges: [] }
    }

    return getLayoutedElements(dagQuery.data)
  }, [dagQuery.data])

  if (dagQuery.isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Task DAG</CardTitle>
          <CardDescription>Loading the dependency graph...</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-[520px] w-full" />
        </CardContent>
      </Card>
    )
  }

  if (dagQuery.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Task DAG</CardTitle>
          <CardDescription>Dependency graph unavailable.</CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-destructive">{getErrorMessage(dagQuery.error)}</p>
        </CardContent>
      </Card>
    )
  }

  if (!dagQuery.data || dagQuery.data.nodes.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Task DAG</CardTitle>
          <CardDescription>No DAG data available for this task yet.</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Task DAG</CardTitle>
        <CardDescription>Explore the upstream and downstream task graph.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="h-[640px] overflow-hidden rounded-lg border">
          <ReactFlow
            fitView
            edges={flowData.edges}
            nodes={flowData.nodes}
            nodeTypes={nodeTypes}
            nodesConnectable={false}
            nodesDraggable={false}
            proOptions={{ hideAttribution: true }}
          >
            <MiniMap pannable zoomable />
            <Controls />
            <Background gap={16} size={1} />
          </ReactFlow>
        </div>
      </CardContent>
    </Card>
  )
}

export function TaskDag({ taskId }: TaskDagProps) {
  return (
    <ReactFlowProvider>
      <TaskDagCanvas taskId={taskId} />
    </ReactFlowProvider>
  )
}
