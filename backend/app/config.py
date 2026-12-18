"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Enterprise AI Knowledge & Research Assistant"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/enterprise_ai"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Deployment & Backend Feature Switches
    DEPLOY_MODE: Literal["local", "aws"] = "local"
    STORAGE_BACKEND: Literal["local", "s3"] = "local"
    QUEUE_BACKEND: Literal["celery", "sqs"] = "celery"
    CACHE_BACKEND: Literal["redis", "dynamodb"] = "redis"
    SECRETS_BACKEND: Literal["env", "ssm"] = "env"
    # Optional document OCR backend keeps default local extraction path
    OCR_BACKEND: Literal["local"] = "local"

    # Qdrant
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION: str = "enterprise_chunks"

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "enterprise-docs"
    MINIO_SECURE: bool = False

    # Auth & Security
    JWT_SECRET_KEY: str = "dev-insecure-secret-key-change-in-production-64-chars-minimum"
    JWT_PREVIOUS_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_HOURS: int = 8
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    RATE_LIMIT_PER_MINUTE: int = 120
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 300
    ALLOW_LOCAL_FALLBACKS: bool = False
    MONTHLY_TOKEN_LIMIT_PER_USER: int = 1_000_000

    # LLM
    LLM_PROVIDER: Literal["ollama", "gemini", "openai", "mock", "groq"] = "ollama"
    LLM_BACKEND: Literal["ollama", "gemini", "openai", "mock", "groq"] | None = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_CHAT_MODEL: str = ""
    GEMINI_HELPER_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSION: int = 768
    GEMINI_EMBED_TPM_BUDGET: int = 24000
    GEMINI_EMBED_QUERY_RESERVE: int = 3000
    GEMINI_EMBED_BATCH_SIZE: int = 32
    INGEST_MAX_CONTINUATIONS: int = 20
    INGEST_CONTINUATION_DELAY_SECONDS: int = 60
    INGEST_SAFETY_MARGIN_SECONDS: int = 45
    REGISTRATION_MODE: Literal["invite", "approval", "open"] | None = None
    REGISTRATION_ENABLED: bool | None = None
    ALLOWED_SIGNUP_DOMAINS: list[str] = []
    AUTO_APPROVE_DOMAINS: list[str] = []
    REGISTER_IP_RATE_LIMIT_PER_HOUR: int = 10
    REGISTER_EMAIL_RATE_LIMIT_PER_HOUR: int = 5
    DEFAULT_QUOTA_MAX_DOCUMENTS: int = 10
    DEFAULT_QUOTA_MAX_STORAGE_MB: int = 50
    DEFAULT_QUOTA_DAILY_CHAT_MESSAGES: int = 100
    DEFAULT_QUOTA_DAILY_IMAGE_ANALYSES: int = 20
    DEFAULT_QUOTA_DAILY_RESEARCH_JOBS: int = 5
    VISION_PROVIDER: Literal["auto", "gemini", "groq", "mock"] = "auto"
    GEMINI_VISION_MODEL: str = ""
    GROQ_VISION_MODEL: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    VISION_RPM_BUDGET: int = 8
    VISION_TPM_BUDGET: int = 24000
    LLM_RPM_BUDGET: int = 15
    LLM_TPM_BUDGET: int = 60000
    MAX_VISION_ITEMS_PER_DOC: int = 30
    MAX_IMAGE_PIXELS: int = 25_000_000
    IMAGE_UPLOAD_MAX_SIZE_MB: int = 10
    CHAT_ATTACHMENT_MAX_COUNT: int = 3
    CHAT_ATTACHMENT_MAX_SIZE_MB: int = 5
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"

    # Embeddings & Reranker
    EMBEDDING_PROVIDER: Literal["local", "openai", "gemini"] = "local"
    EMBEDDING_BACKEND: Literal["local", "openai", "gemini"] | None = None
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"

    # RAG & Guardrails
    RETRIEVAL_TOP_K_CANDIDATES: int = 40
    RERANK_TOP_K: int = 8
    RETRIEVAL_SCORE_THRESHOLD: float = 0.01
    SEMANTIC_CACHE_THRESHOLD: float = 0.95
    SEMANTIC_CACHE_TTL_SECONDS: int = 3600
    PII_MASKING_ENABLED: bool = False
    FAITHFULNESS_THRESHOLD: float = 0.70
    CONTEXTUAL_RETRIEVAL: bool = True
    MAX_FIGURES_PER_DOC: int = 8

    # Training & Promotion
    PROMOTION_MIN_DELTA: float = 0.02
    MAX_FAITHFULNESS_REGRESSION: float = 0.02

    # Optional Observability
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"

    # Sandbox & Upload Limits
    SANDBOX_TIMEOUT_SECONDS: int = 5
    UPLOAD_MAX_SIZE_MB: int = 50
    CLOUD_UPLOAD_MAX_SIZE_MB: int = 10
    MAX_DOCS_PER_USER_CLOUD: int = 50

    # AWS Serverless Resources (used when DEPLOY_MODE=aws or LocalStack)
    AWS_REGION: str = "ap-south-1"
    AWS_ENDPOINT_URL: str = ""
    CUSTOM_DOMAIN: str = ""
    S3_BUCKET: str = ""
    PRESIGNED_URL_TTL_SECONDS: int = 300
    SQS_QUEUE_URL: str = ""
    SQS_REPORT_QUEUE_URL: str = ""
    SQS_WAIT_SECONDS: int = 20
    DYNAMODB_JOBS_TABLE: str = "enterprise-rag-jobs"
    DYNAMODB_CACHE_TABLE: str = "enterprise-rag-cache"
    DYNAMODB_RATELIMIT_TABLE: str = "enterprise-rag-ratelimit"
    SSM_PREFIX: str = "/enterprise-rag/prod"

    @property
    def is_aws_mode(self) -> bool:
        """Return True when deployed in serverless AWS mode."""
        return self.DEPLOY_MODE == "aws"

    @property
    def active_storage_backend(self) -> str:
        return "s3" if (self.STORAGE_BACKEND == "s3" or self.is_aws_mode) else "local"

    @property
    def active_queue_backend(self) -> str:
        return "sqs" if (self.QUEUE_BACKEND == "sqs" or self.is_aws_mode) else "celery"

    @property
    def active_cache_backend(self) -> str:
        return "dynamodb" if (self.CACHE_BACKEND == "dynamodb" or self.is_aws_mode) else "redis"

    @property
    def active_secrets_backend(self) -> str:
        return "ssm" if (self.SECRETS_BACKEND == "ssm" or self.is_aws_mode) else "env"

    @property
    def active_llm_backend(self) -> str:
        return self.LLM_BACKEND or self.LLM_PROVIDER

    @property
    def active_embedding_backend(self) -> str:
        return self.EMBEDDING_BACKEND or self.EMBEDDING_PROVIDER

    @property
    def active_gemini_chat_model(self) -> str:
        return self.GEMINI_CHAT_MODEL or self.GEMINI_MODEL

    @property
    def active_gemini_vision_model(self) -> str:
        return self.GEMINI_VISION_MODEL or self.GEMINI_HELPER_MODEL or self.GEMINI_MODEL

    @property
    def effective_registration_mode(self) -> Literal["invite", "approval", "open"]:
        """Resolve signup mode from REGISTRATION_MODE, alias, and deploy mode."""
        if self.REGISTRATION_MODE is not None:
            return self.REGISTRATION_MODE
        if self.REGISTRATION_ENABLED is not None:
            if not self.REGISTRATION_ENABLED:
                return "invite"
            return "approval" if self.is_aws_mode else "open"
        return "approval" if self.is_aws_mode else "open"

    @property
    def registration_is_enabled(self) -> bool:
        """Public signup route/UI active whenever REGISTRATION_MODE != invite."""
        return self.effective_registration_mode != "invite"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance (loading SSM parameters if SECRETS_BACKEND=ssm)."""
    cfg = Settings()
    if cfg.SECRETS_BACKEND == "ssm" or cfg.DEPLOY_MODE == "aws":
        from app.core.secrets import load_secrets_into_settings

        load_secrets_into_settings(cfg)
    return cfg


def validate_runtime_settings(settings: Settings | None = None) -> None:
    """Validate required environment variables and refuse insecure defaults in production."""
    cfg = settings or get_settings()
    if cfg.ENVIRONMENT.lower() == "production":
        if (
            not cfg.JWT_SECRET_KEY
            or "dev-insecure" in cfg.JWT_SECRET_KEY
            or "replace-this" in cfg.JWT_SECRET_KEY
            or len(cfg.JWT_SECRET_KEY) < 32
        ):
            raise RuntimeError(
                "Invalid JWT_SECRET_KEY for production: must be >= 32 chars and non-default."
            )
        if cfg.active_storage_backend == "local" and cfg.MINIO_SECRET_KEY == "minioadmin":
            raise RuntimeError(
                "Invalid MINIO_SECRET_KEY for production: cannot use default 'minioadmin'."
            )
        if cfg.ALLOW_LOCAL_FALLBACKS:
            raise RuntimeError("ALLOW_LOCAL_FALLBACKS must be false in production.")
