from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Hermes Agent Platform"
    database_url: str = "postgresql+psycopg://hermes:hermes@localhost:5432/hermes"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend_url: str = "redis://localhost:6379/1"
    admin_api_key: str = "change-me"
    openai_api_base: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    model_request_timeout_seconds: float = 60
    task_max_runtime_seconds: int = 300
    task_retry_limit: int = 3
    task_retry_backoff_seconds: int = 5
    file_storage_root: str = "./storage"
    file_max_size_bytes: int = 25 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
