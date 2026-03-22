from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://taskcenter_user:password@postgres:5432/taskcenter"
    HATCHET_API_URL: str = "http://hatchet-dashboard:8080"
    HATCHET_CLIENT_TOKEN: str = ""
    HATCHET_RUNTIME_WORKFLOW: str = "taskcenter-dispatch"
    GRAPHITI_URL: str = "http://graphiti-server:8000"
    CLAWCLUSTER_BRIDGE_URL: str = "http://task-center-bridge:8104/api/v1/dispatches"
    OUTLINE_URL: str = ""
    OUTLINE_INTERNAL_URL: str = "http://outline:3000"
    OUTLINE_API_TOKEN: str = ""
    RUNTIME_ENABLED: bool = False
    RUNTIME_EXECUTION_MODE: str = "hatchet"
    RUNTIME_POLL_INTERVAL_SECONDS: float = 5.0
    AUTO_INTAKE_ENABLED: bool = False
    AUTO_PROJECT_GRAPHITI: bool = False
    SECRET_KEY: str = "change-me"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "*"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origins(self) -> list[str]:
        if self.CORS_ORIGINS.strip() == "*":
            return ["*"]

        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
