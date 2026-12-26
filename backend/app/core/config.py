from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "HumanScriptAI"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8580"]

    # Security
    jwt_secret: str = Field(default="change-me-in-production-please-32+chars", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # Data stores
    database_url: str = "postgresql+asyncpg://hsai:hsai@localhost:55450/humanscriptai"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    redis_url: str = "redis://localhost:56390/0"
    celery_broker_url: str = "redis://localhost:56390/1"
    celery_result_backend: str = "redis://localhost:56390/2"
    celery_eager: bool = False

    # Object storage (S3 compatible)
    s3_endpoint_url: str | None = "http://localhost:9320"
    s3_access_key: str = "hsai-minio"
    s3_secret_key: str = "hsai-minio-secret"
    s3_bucket: str = "humanscriptai-documents"
    s3_region: str = "us-east-1"
    max_upload_mb: int = 40

    # LLM providers. Ollama is the default (zero API cost); paid providers are optional.
    ollama_base_url: str = "http://localhost:11434"
    ollama_model_light: str = "qwen2.5:3b"
    ollama_model_standard: str = "qwen2.5:7b"
    ollama_model_heavy: str = "gemma3:12b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_s: float = 600.0
    ollama_num_ctx: int = 8192

    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    # Any OpenAI-compatible inference server (vLLM, LM Studio, Together, Groq ...)
    compat_api_key: str | None = None
    compat_base_url: str | None = None
    compat_model: str | None = None
    groq_llm_api_key: str | None = None
    groq_llm_base_url: str | None = None
    groq_llm_model: str | None = None
    # Paid model tiers (comma separated: light,standard,heavy) - never hardcoded in code paths.
    openai_models: str = "gpt-4o-mini,gpt-4o-mini,gpt-4o"
    anthropic_models: str = "claude-3-5-haiku-latest,claude-3-5-sonnet-latest,claude-3-5-sonnet-latest"
    gemini_models: str = "gemini-1.5-flash,gemini-1.5-flash,gemini-1.5-pro"
    # USD per 1M tokens "model=input/output;..." used for cost tracking
    model_pricing: str = (
        "gpt-4o-mini=0.15/0.60;gpt-4o=2.50/10.00;claude-3-5-haiku-latest=0.80/4.00;"
        "claude-3-5-sonnet-latest=3.00/15.00;gemini-1.5-flash=0.075/0.30;gemini-1.5-pro=1.25/5.00"
    )
    llm_max_retries: int = 2
    llm_provider: Literal["openai", "groq"] = "openai"
    llm_model: str = ""
    llm_api_key: str = Field(default="", repr=False)
    llm_base_url: str = ""
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_max_tokens: int = Field(default=4096, ge=128, le=32768)
    llm_timeout: float = Field(default=180, gt=0, le=600)
    llm_analysis_model: str = ""
    llm_structure_model: str = ""
    llm_language_model: str = ""
    llm_validation_model: str = ""

    @field_validator("llm_temperature", mode="before")
    @classmethod
    def optional_temperature(cls, value):
        return None if value == "" else value

    # "local_first": always prefer Ollama, escalate to paid providers only if allowed & needed.
    # "quality_first": prefer best configured paid model for heavy tasks.
    llm_routing_policy: Literal["local_first", "quality_first", "local_only"] = "local_first"
    llm_allow_paid_fallback: bool = True
    embedding_dim: int = 768

    # Academic APIs
    contact_email: str = "research@humanscriptai.local"
    openalex_api_key: str | None = Field(default=None, repr=False)
    semantic_scholar_api_key: str | None = None
    academic_http_timeout_s: float = 20.0

    # Email / SMTP (for password reset & notifications)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    mail_from: str | None = None
    feedback_notify_email: str | None = None

    # Rate limits (requests per minute per user)
    rate_limit_per_minute: int = 120
    ai_rate_limit_per_minute: int = 20
    default_monthly_token_quota: int = 2_000_000
    multi_model_validation_enabled: bool = True
    multi_model_validation_max_models: int = 3
    multi_model_validation_min_score: int = 72
    assessment_max_words: int = Field(default=15000, ge=200, le=50000)
    assessment_daily_jobs: int = Field(default=40, ge=2, le=1000)
    free_trial_days: int = 14
    free_trial_monthly_quota: int = 5_000_000
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    # Live Razorpay accounts for Indian merchants settle in INR only (no international
    # payments) unless RBI/Razorpay has explicitly enabled cross-border settlement.
    # Plans are priced/displayed in USD, but the actual charge is converted to this
    # currency using a live USD->INR rate fetched at order-creation time.
    razorpay_settlement_currency: str = "INR"
    fx_rate_provider_url: str = "https://open.er-api.com/v6/latest/USD"
    fx_rate_http_timeout_s: float = 8.0
    # Used only if the live FX lookup fails and no prior successful rate is cached in memory.
    fx_rate_fallback_usd_inr: float = 83.0
    app_base_url: str = "http://localhost:8580"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_oauth_redirect_uri: str = "http://localhost:8580/api/v1/auth/google/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
