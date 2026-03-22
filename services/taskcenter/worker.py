from __future__ import annotations

from uuid import UUID

from hatchet_sdk import Context, Hatchet
from pydantic import BaseModel

from app.config import settings
from app.database import SessionLocal
from app.models.dispatches import Dispatch
from app.services.dispatch_executor import DispatchExecutor
from app.services.hatchet_auth import prepare_hatchet_sdk_environment
from app.services.runtime_supervisor import RuntimeSupervisor


prepare_hatchet_sdk_environment()
hatchet = Hatchet()


class DispatchInput(BaseModel):
    dispatch_id: UUID


async def _execute_dispatch(dispatch_id: UUID) -> dict[str, str]:
    async with SessionLocal() as session:
        dispatch = await session.get(Dispatch, dispatch_id)
        if dispatch is None:
            raise RuntimeError(f"Dispatch {dispatch_id} not found")

        supervisor = RuntimeSupervisor(session)
        await supervisor.mark_dispatch_started(dispatch)
        await session.commit()

        await DispatchExecutor(session).execute(dispatch)
        await session.commit()

        return {
            "dispatch_id": str(dispatch.id),
            "state": dispatch.state,
        }


@hatchet.task(name=settings.HATCHET_RUNTIME_WORKFLOW, input_validator=DispatchInput)
async def taskcenter_dispatch(input: DispatchInput, ctx: Context) -> dict[str, str]:
    return await _execute_dispatch(input.dispatch_id)


def main() -> None:
    worker = hatchet.worker(
        "taskcenter-runtime-worker",
        workflows=[taskcenter_dispatch],
        slots=10,
    )
    worker.start()


if __name__ == "__main__":
    main()
