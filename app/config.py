from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Hermes Agent Platform"
    database_url: str = "postgresql+psycopg://hermes:hermes@localhost:5432/hermes"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend_url: str = "redis://localhost:6379/1"
    admin_api_key: str = "change-me"
    openai_api_base: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    model_credential_encryption_key: str | None = None
    embedding_model: str = "text-embedding-3-small"
    memory_auto_extract: bool = True
    memory_ttl_days: int = Field(default=90, ge=1)
    memory_max_long_term_entries: int = Field(default=200, ge=1)
    opencode_password: str | None = None
    opencode_model: str = "openai/gpt-4.1"
    opencode_timeout_seconds: int = Field(default=270, ge=1)
    opencode_health_timeout_seconds: float = Field(default=5, gt=0)
    opencode_attachment_max_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
    opencode_runtime_concurrency_limit: int = Field(default=8, ge=1)
    opencode_workspace_root: str = "./workspaces"
    opencode_workspace_mount: str | None = None
    opencode_runtime_hosts: str = "opencode"
    cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_format: str = "text"
    log_level: str = "INFO"
    model_request_timeout_seconds: float = 60
    task_max_runtime_seconds: int = 300
    task_retry_limit: int = 3
    task_retry_backoff_seconds: int = 5
    file_storage_root: str = "./storage"
    file_max_size_bytes: int = 25 * 1024 * 1024
    available_models: str = "gpt-4o-mini"
    enforce_model_catalog: bool = False
    webhook_allow_private_networks: bool = False
    routing_rules_file: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def model_catalog(self) -> list[str]:
        return [model.strip() for model in self.available_models.split(",") if model.strip()]

    @property
    def task_max_attempts(self) -> int:
        """TASK_RETRY_LIMIT counts total attempts, so retries are always one fewer."""
        return max(1, self.task_retry_limit)

    @property
    def task_max_attempts_seconds(self) -> int:
        """Worst-case wall clock for one Celery task, including backoff and hard-kill margin."""
        attempts = self.task_max_attempts
        return (
            attempts * (self.task_max_runtime_seconds + 30)
            + self.task_retry_backoff_seconds * (2 ** (attempts - 1) - 1)
            + 30
        )


settings = Settings()
