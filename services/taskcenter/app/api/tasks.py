from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models.entities import Entity
from ..models.tasks import AcceptanceResult, AcceptanceSpec, Task, TaskEdge, TaskEntity, TaskMessage
from ..schemas.tasks import (
    AcceptanceResultCreate,
    AcceptanceResultResponse,
    AcceptanceSpecCreate,
    AcceptanceSpecResponse,
    TaskCreate,
    TaskDagResponse,
    TaskDetailResponse,
    TaskEdgeCreate,
    TaskEdgeResponse,
    TaskEntityLinkCreate,
    TaskEntityLinkResponse,
    TaskMessageCreate,
    TaskMessageResponse,
    TaskResponse,
    TaskUpdate,
)


router = APIRouter(tags=["tasks"])


async def _get_task_or_404(session: AsyncSession, task_id: UUID) -> Task:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


@router.post("/", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(payload: TaskCreate, session: AsyncSession = Depends(get_session)) -> Task:
    task = Task(**payload.model_dump())
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task


@router.get("/{task_id}", response_model=TaskDetailResponse)
async def get_task(task_id: UUID, session: AsyncSession = Depends(get_session)) -> TaskDetailResponse:
    task = await _get_task_or_404(session, task_id)

    entities_result = await session.execute(
        select(TaskEntity).where(TaskEntity.task_id == task_id).order_by(TaskEntity.relationship.asc())
    )
    edges_result = await session.execute(
        select(TaskEdge)
        .where(or_(TaskEdge.source_task_id == task_id, TaskEdge.target_task_id == task_id))
        .order_by(TaskEdge.created_at.asc())
    )
    messages_result = await session.execute(
        select(TaskMessage).where(TaskMessage.task_id == task_id).order_by(TaskMessage.created_at.asc())
    )

    return TaskDetailResponse(
        task=TaskResponse.model_validate(task),
        entities=[TaskEntityLinkResponse.model_validate(item) for item in entities_result.scalars().all()],
        edges=[TaskEdgeResponse.model_validate(item) for item in edges_result.scalars().all()],
        messages=[TaskMessageResponse.model_validate(item) for item in messages_result.scalars().all()],
    )


@router.get("/", response_model=list[TaskResponse])
async def list_tasks(
    workspace_id: UUID = Query(...),
    state: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[Task]:
    statement = select(Task).where(Task.workspace_id == workspace_id)
    if state:
        statement = statement.where(Task.state == state)
    statement = statement.order_by(Task.updated_at.desc())
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.patch("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    session: AsyncSession = Depends(get_session),
) -> Task:
    task = await _get_task_or_404(session, task_id)
    updates = payload.model_dump(exclude_unset=True)

    for field_name, value in updates.items():
        setattr(task, field_name, value)

    task.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(task)
    return task


@router.post("/{task_id}/entities", response_model=TaskEntityLinkResponse, status_code=status.HTTP_201_CREATED)
async def link_task_entity(
    task_id: UUID,
    payload: TaskEntityLinkCreate,
    session: AsyncSession = Depends(get_session),
) -> TaskEntity:
    await _get_task_or_404(session, task_id)

    entity = await session.get(Entity, payload.entity_id)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")

    task_entity = TaskEntity(task_id=task_id, **payload.model_dump())
    session.add(task_entity)
    await session.commit()
    await session.refresh(task_entity)
    return task_entity


@router.post("/{task_id}/edges", response_model=TaskEdgeResponse, status_code=status.HTTP_201_CREATED)
async def create_task_edge(
    task_id: UUID,
    payload: TaskEdgeCreate,
    session: AsyncSession = Depends(get_session),
) -> TaskEdge:
    task = await _get_task_or_404(session, task_id)
    await _get_task_or_404(session, payload.target_task_id)

    edge = TaskEdge(
        workspace_id=task.workspace_id,
        source_task_id=task_id,
        target_task_id=payload.target_task_id,
        edge_kind=payload.edge_kind,
        metadata_json=payload.metadata_json,
    )
    session.add(edge)
    await session.commit()
    await session.refresh(edge)
    return edge


@router.post("/{task_id}/messages", response_model=TaskMessageResponse, status_code=status.HTTP_201_CREATED)
async def add_task_message(
    task_id: UUID,
    payload: TaskMessageCreate,
    session: AsyncSession = Depends(get_session),
) -> TaskMessage:
    await _get_task_or_404(session, task_id)
    message = TaskMessage(task_id=task_id, **payload.model_dump())
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return message


@router.post("/{task_id}/acceptance-specs", response_model=AcceptanceSpecResponse, status_code=status.HTTP_201_CREATED)
async def add_acceptance_spec(
    task_id: UUID,
    payload: AcceptanceSpecCreate,
    session: AsyncSession = Depends(get_session),
) -> AcceptanceSpec:
    await _get_task_or_404(session, task_id)
    spec = AcceptanceSpec(task_id=task_id, **payload.model_dump())
    session.add(spec)
    await session.commit()
    await session.refresh(spec)
    return spec


@router.post("/{task_id}/acceptance-results", response_model=AcceptanceResultResponse, status_code=status.HTTP_201_CREATED)
async def add_acceptance_result(
    task_id: UUID,
    payload: AcceptanceResultCreate,
    session: AsyncSession = Depends(get_session),
) -> AcceptanceResult:
    await _get_task_or_404(session, task_id)

    spec = await session.get(AcceptanceSpec, payload.spec_id)
    if spec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Acceptance spec not found")
    if spec.task_id != task_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Acceptance spec does not belong to task")

    result = AcceptanceResult(task_id=task_id, **payload.model_dump())
    session.add(result)
    await session.commit()
    await session.refresh(result)
    return result


@router.get("/{task_id}/dag", response_model=TaskDagResponse)
async def get_task_dag(task_id: UUID, session: AsyncSession = Depends(get_session)) -> TaskDagResponse:
    root_task = await _get_task_or_404(session, task_id)
    discovered: set[UUID] = {task_id}
    frontier: set[UUID] = {task_id}
    edges_by_id: dict[UUID, TaskEdge] = {}

    while frontier:
        current_ids = list(frontier)
        result = await session.execute(
            select(TaskEdge).where(
                TaskEdge.workspace_id == root_task.workspace_id,
                or_(TaskEdge.source_task_id.in_(current_ids), TaskEdge.target_task_id.in_(current_ids)),
            )
        )
        next_frontier: set[UUID] = set()

        for edge in result.scalars().all():
            edges_by_id[edge.id] = edge
            if edge.source_task_id not in discovered:
                discovered.add(edge.source_task_id)
                next_frontier.add(edge.source_task_id)
            if edge.target_task_id not in discovered:
                discovered.add(edge.target_task_id)
                next_frontier.add(edge.target_task_id)

        frontier_tasks_result = await session.execute(select(Task).where(Task.id.in_(current_ids)))
        parent_ids = {
            task.parent_task_id
            for task in frontier_tasks_result.scalars().all()
            if task.parent_task_id is not None
        }
        if parent_ids:
            parent_tasks_result = await session.execute(
                select(Task).where(
                    Task.workspace_id == root_task.workspace_id,
                    Task.id.in_(list(parent_ids)),
                )
            )
            for task in parent_tasks_result.scalars().all():
                if task.id not in discovered:
                    discovered.add(task.id)
                    next_frontier.add(task.id)

        child_tasks_result = await session.execute(
            select(Task).where(
                Task.workspace_id == root_task.workspace_id,
                Task.parent_task_id.in_(current_ids),
            )
        )
        for task in child_tasks_result.scalars().all():
            if task.id not in discovered:
                discovered.add(task.id)
                next_frontier.add(task.id)

        frontier = next_frontier

    tasks_result = await session.execute(select(Task).where(Task.id.in_(list(discovered))).order_by(Task.created_at.asc()))
    nodes = [TaskResponse.model_validate(task) for task in tasks_result.scalars().all()]
    edges = [TaskEdgeResponse.model_validate(edge) for edge in sorted(edges_by_id.values(), key=lambda item: item.created_at)]
    return TaskDagResponse(root_task_id=task_id, nodes=nodes, edges=edges)
