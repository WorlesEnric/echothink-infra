from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..database import engine


router = APIRouter(tags=["health"])


@router.get("/")
async def root() -> dict[str, str]:
    return {"status": "ok", "service": "taskcenter"}


@router.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


 @router.get("/ready", response_model=None)
async def readiness() -> dict[str, bool] | JSONResponse:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return {"ready": True}
    except Exception:
        return JSONResponse(status_code=503, content={"ready": False})
