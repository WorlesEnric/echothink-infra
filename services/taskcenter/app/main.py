import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import actors, dispatches, entities, events, health, tasks, webhooks
from .config import settings
from .database import engine


logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Task Center starting")
    yield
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
app.include_router(webhooks.router, prefix="/api/v1/webhooks")
