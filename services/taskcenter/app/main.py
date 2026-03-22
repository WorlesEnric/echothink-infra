import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import actors, dispatches, entities, events, health, runtime, schedules, tasks, webhooks
from .config import settings
from .database import SessionLocal, engine
from .services.runtime_coordinator import RuntimeCoordinator


logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger(__name__)


async def _runtime_loop(stop_event: asyncio.Event) -> None:
    logger.info(
        "Task Center runtime loop started mode=%s interval=%.2fs",
        settings.RUNTIME_EXECUTION_MODE,
        settings.RUNTIME_POLL_INTERVAL_SECONDS,
    )
    while not stop_event.is_set():
        try:
            async with SessionLocal() as session:
                await RuntimeCoordinator(session).run_once()
        except Exception:
            logger.exception("Task Center runtime loop tick failed")

        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=max(settings.RUNTIME_POLL_INTERVAL_SECONDS, 0.1),
            )
        except TimeoutError:
            continue

    logger.info("Task Center runtime loop stopped")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Task Center starting")
    stop_event = asyncio.Event()
    runtime_task: asyncio.Task[None] | None = None
    if settings.RUNTIME_ENABLED:
        runtime_task = asyncio.create_task(_runtime_loop(stop_event))
    yield
    stop_event.set()
    if runtime_task is not None:
        await runtime_task
    await engine.dispose()


app = FastAPI(title="EchoThink Task Center", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(actors.router, prefix="/api/v1/actors")
app.include_router(entities.router, prefix="/api/v1/entities")
app.include_router(events.router, prefix="/api/v1/events")
app.include_router(tasks.router, prefix="/api/v1/tasks")
app.include_router(dispatches.router, prefix="/api/v1/dispatches")
app.include_router(schedules.router, prefix="/api/v1/schedules")
app.include_router(runtime.router, prefix="/api/v1/runtime")
app.include_router(webhooks.router, prefix="/api/v1/webhooks")
