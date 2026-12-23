from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_OPENCODE_PROVIDER = "hermes"
MEMORY_VECTOR_DIMENSIONS = 1536


class Settings(BaseSettings):
    app_name: str = "Hermes Agent Platform"
    database_url: str = "postgresql+psycopg://hermes:hermes@localhost:5432/hermes"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend_url: str = "redis://localhost:6379/1"
    # No default on purpose: an unset key leaves the whole administrator surface answering 401
    # instead of answering to a string every reader of this repository knows.
    admin_api_key: str | None = None
    openai_api_base: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    model_credential_encryption_key: str | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_api_base: str | None = None
    embedding_api_key: str | None = None
    embedding_dimensions: int = Field(default=MEMORY_VECTOR_DIMENSIONS, ge=1)
    memory_auto_extract: bool = True
    memory_ttl_days: int = Field(default=90, ge=1)
    memory_max_long_term_entries: int = Field(default=200, ge=1)
    opencode_password: str | None = None
    opencode_provider: str = DEFAULT_OPENCODE_PROVIDER
    opencode_model: str = ""
    opencode_timeout_seconds: int = Field(default=270, ge=1)
    opencode_turn_timeout_seconds: int = Field(default=240, ge=5)
    # A never-opened directory needs 15-21 s before its model registry answers; the first turn
    # there fails with "Model unavailable". Bounded re-submission absorbs that, 0 disables it.
    opencode_cold_start_retries: int = Field(default=2, ge=0, le=5)
    opencode_cold_start_retry_seconds: int = Field(default=8, ge=1, le=30)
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
    # Ask an OpenAI-compatible stream for its final usage frame. Set false only for a gateway
    # that rejects the field; a streamed call then books zero tokens instead of failing.
    model_stream_include_usage: bool = True
    model_default_max_tokens: int = Field(default=4096, ge=1)
    task_max_runtime_seconds: int = 300
    task_retry_limit: int = 3
    task_retry_backoff_seconds: int = 5
    file_storage_root: str = "./storage"
    file_max_size_bytes: int = 25 * 1024 * 1024
    enforce_model_catalog: bool = True
    # The marketplace gate (subscription + quota) refuses calls that hit a listed product. One
    # switch for the whole gate: set it false to stand the refusals down without a rebuild.
    marketplace_gate_enabled: bool = True
    webhook_allow_private_networks: bool = False
    # The vendor endpoint an administrator stores is dialled with that vendor's token, so the
    # private-address screen that webhooks already run applies to it too. Set true only where the
    # "vendor" is deliberately a service inside this network.
    model_provider_allow_private_networks: bool = False
    # Credential encryption: the active key is version MODEL_CREDENTIAL_KEY_VERSION, and any older
    # version named here ("2=<key>,1=<key>") still decrypts the rows that were written under it.
    # Without this, rotating MODEL_CREDENTIAL_ENCRYPTION_KEY makes every stored token unreadable.
    model_credential_key_version: str = Field(default="1", pattern=r"^[0-9A-Za-z._-]{1,16}$")
    model_credential_legacy_keys: str = ""
    # Failed-credential counts are per process unless a shared store is named, which lets one worker
    # pool answer a key spray with one budget instead of one per worker. Empty keeps the in-process
    # window, which is what a single-worker deployment already needs.
    auth_fail_store_url: str = ""
    routing_rules_file: str | None = None
    # Credential-failure throttle: failed Bearer keys are counted per client address, and once a
    # window holds ``limit`` of them the route answers 429 instead of comparing again. The admin
    # side is stricter because one key governs every tenant; 0 disables that side on its own.
    auth_fail_window_seconds: int = Field(default=60, ge=1)
    auth_admin_fail_limit: int = Field(default=10, ge=0)
    auth_tenant_fail_limit: int = Field(default=30, ge=0)
    # The entry proxy forwards X-Forwarded-For (deploy/nginx-hermes.conf.example). Set this true
    # only while the API sits behind that proxy: with it off, every browser shares the proxy's
    # bucket; with it on in a direct deployment, a client can claim any address and dodge its own.
    trust_forwarded_for: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _normalize_opencode_selection(self) -> "Settings":
        # Compose passes an empty value when the deployment file omits a key; that must not
        # beat the code default for the provider segment.
        self.opencode_provider = self.opencode_provider.strip() or DEFAULT_OPENCODE_PROVIDER
        self.opencode_model = self.opencode_model.strip()
        return self

    @model_validator(mode="after")
    def _check_embedding_contract(self) -> "Settings":
        # A dimension that disagrees with the pgvector column only fails on the first memory
        # insert, so it is checked at load. The model catalog is not a setting any more: it is
        # derived from the model_providers rows and validated where a session is available.
        if self.embedding_dimensions != MEMORY_VECTOR_DIMENSIONS:
            raise ValueError(
                f"EMBEDDING_DIMENSIONS={self.embedding_dimensions} does not match the "
                f"memory_entries.embedding column width {MEMORY_VECTOR_DIMENSIONS}; migrate the "
                "column and re-embed the stored history before changing this value"
            )
        return self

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
