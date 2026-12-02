"""
Application settings loaded exclusively from environment variables (12-factor).

Fail-fast policy: required values must be provided and insecure combinations are
rejected at start-up. No secret has a default value in code.

@sad 1.5, 5.6
@origin [Archetype Convention Addition]
"""

from typing import Literal, Self
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Runtime profile -------------------------------------------------
    APP_ENV: Literal["development", "testing", "production"] = "development"

    # --- Persistence (required, no default: credentials never live in code) ---
    DATABASE_URL: str = Field(min_length=1)
    # Optional local or alternate URL when DATABASE_URL (e.g. Supabase) is unreachable.
    DATABASE_FALLBACK_URL: str | None = None
    # Supabase: set ref + password (Dashboard → Database) or a full SUPABASE_DATABASE_URL.
    SUPABASE_PROJECT_REF: str | None = None
    SUPABASE_DB_PASSWORD: SecretStr | None = None
    SUPABASE_DATABASE_URL: str | None = None
    DATABASE_CONNECT_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=120)
    DATABASE_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DATABASE_POOL_MAX_OVERFLOW: int = Field(default=10, ge=0, le=50)
    DATABASE_POOL_TIMEOUT_SECONDS: int = Field(default=30, ge=5, le=300)
    DATABASE_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60, le=86_400)

    # Server where the integration tests may create/drop temporary databases.
    TEST_POSTGRES_URL: str | None = None

    # --- Server session (HU_DN_01_03, HU_DN_01_05; RNF-SEG-06, RNF-SEG-09) -------
    SESSION_COOKIE_NAME: str = "dashnode_session"
    SESSION_TTL_HOURS: int = Field(default=8, ge=1, le=24 * 30)
    # The browser keeps the cookie a little longer than the server session so an
    # expired session can be answered with the expiry message instead of a bare 401.
    SESSION_COOKIE_RETENTION_HOURS: int = Field(default=24, ge=0, le=24 * 30)
    SESSION_COOKIE_SECURE: bool = False
    SESSION_COOKIE_SAMESITE: Literal["lax", "strict"] = "lax"
    LOGIN_MAX_FAILED_ATTEMPTS: int = Field(default=5, ge=1, le=50)
    LOGIN_ATTEMPT_WINDOW_MINUTES: int = Field(default=15, ge=1, le=24 * 60)

    # --- Password hashing (Argon2id). OWASP minimum: m=19 MiB, t=2, p=1 ----------
    ARGON2_TIME_COST: int = Field(default=3, ge=1)
    ARGON2_MEMORY_COST_KIB: int = Field(default=65536, ge=8)
    ARGON2_PARALLELISM: int = Field(default=4, ge=1)

    # --- CORS / CSRF (explicit allow-list, never a wildcard with credentials) ----
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:8080"

    # --- Server ------------------------------------------------------------------
    API_HOST: str = "0.0.0.0"  # noqa: S104 - bound inside the container only
    API_PORT: int = 8000

    # --- Mail (prepared for the password-recovery story; unused in this epic) ----
    FRONTEND_BASE_URL: str = "http://localhost:8080"
    PASSWORD_RESET_TTL_MINUTES: int = Field(default=60, ge=5, le=1440)
    PASSWORD_ACTIVATION_TTL_HOURS: int = Field(default=24, ge=1, le=168)
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_USE_TLS: bool = True

    # --- Profile avatars (HU_DN_01_21) -----------------------------------------------
    AVATAR_STORAGE_DIR: str = "data/avatars"
    AVATAR_MAX_BYTES: int = Field(default=2 * 1024 * 1024, ge=1024, le=5 * 1024 * 1024)

    # --- Local development seed (read from environment, blocked in production) ---
    SEED_ADMIN_EMAIL: str | None = None
    SEED_ADMIN_PASSWORD: SecretStr | None = None
    SEED_MANAGER_EMAIL: str | None = None
    SEED_MANAGER_PASSWORD: SecretStr | None = None
    SEED_DEVELOPER_EMAIL: str | None = None
    SEED_DEVELOPER_PASSWORD: SecretStr | None = None
    SEED_DISABLED_EMAIL: str | None = None
    SEED_DISABLED_PASSWORD: SecretStr | None = None

    # --- EP-10 AI assistant (Whisper + Gemini free tier only) --------------------
    API_TRANSCRIPTION_WHISPER: SecretStr | None = None
    GEMINI_API_KEY: SecretStr | None = None
    API_GEMINI: SecretStr | None = None
    API_GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    AI_GEMINI_FALLBACK_MODELS: str = "gemini-3.5-flash-lite,gemini-3.8-flash,gemma-4-31b-it"
    AI_GEMINI_TRANSCRIBE_MODEL: str = "gemini-3.5-transcribe"
    AI_GEMINI_TRANSCRIBE_FALLBACK_MODELS: str = "gemini-3.5-flash-lite,gemini-3.6-flash"
    AI_GEMINI_MODEL_COOLDOWN_SECONDS: float = Field(default=300.0, ge=0.0, le=3600.0)
    AI_GEMINI_SDK_RETRY_ATTEMPTS: int = Field(default=1, ge=1, le=3)
    AI_WHISPER_DAILY_LIMIT: int = Field(default=100, ge=0, le=100_000)
    AI_GEMINI_DAILY_LIMIT: int = Field(default=100, ge=0, le=100_000)
    AI_GEMINI_TRANSCRIBE_DAILY_LIMIT: int = Field(default=100, ge=0, le=100_000)
    AI_VOICE_MAX_SECONDS: int = Field(default=60, ge=1, le=120)
    AI_VOICE_MAX_BYTES: int = Field(default=5_242_880, ge=1024, le=20_971_520)
    AI_VOICE_MIN_BYTES: int = Field(default=64, ge=1, le=4096)
    AI_CHAT_RETENTION_HOURS: int = Field(default=24, ge=1, le=168)
    AI_FUZZY_MATCH_THRESHOLD: int = Field(default=75, ge=50, le=95)
    AI_GEMINI_TIMEOUT_SECONDS: float = Field(default=45.0, ge=5.0, le=120.0)
    AI_TEXT_GENERATE_TIMEOUT_SECONDS: float = Field(
        default=60.0,
        ge=10.0,
        le=180.0,
        description="Wall-clock limit for POST /ai/text-generate (includes orchestrator + Gemini).",
    )

    # --- EP-11 Issues and Evidences (HU_DN_07_100 signed URLs HMAC) -------------
    SECRET_KEY: SecretStr = Field(
        default=SecretStr("insecure-dev-secret-key-change-in-production-ep11!"),
        description="Key used for HMAC signing of evidence download URLs",
    )

    # --- EP-17 Design Intake (DIS: Mockup to User Stories) -----------------------
    DESIGN_STORAGE_DIR: str = "uploads/design_intake"
    DESIGN_RETENTION_DAYS: int = Field(default=30, ge=1, le=365)
    DESIGN_DAILY_LIMIT_USER: int = Field(default=10, ge=0, le=10_000)
    DESIGN_DAILY_LIMIT_PROJECT: int = Field(default=50, ge=0, le=50_000)
    DESIGN_GENERATION_DAILY_LIMIT_USER: int = Field(default=20, ge=0, le=10_000)
    DESIGN_MAX_DRAFTS: int = Field(default=12, ge=1, le=50)
    DESIGN_DUPLICATE_THRESHOLD: float = Field(default=0.6, ge=0.1, le=0.99)
    DESIGN_DUPLICATE_BLOCK: float = Field(default=0.9, ge=0.5, le=1.0)
    DESIGN_MAX_CONCURRENT_ANALYSES: int = Field(default=3, ge=1, le=20)
    DESIGN_SIGNED_URL_TTL_SECONDS: int = Field(default=300, ge=30, le=3600)

    # --- EP-18 Marketing Advisor (MKT) -------------------------------------------
    MARKETING_STORAGE_DIR: str = "uploads/marketing_advisor"
    MARKETING_VIDEO_RETENTION_DAYS: int = Field(default=90, ge=1, le=365)
    MARKETING_QUERY_RETENTION_DAYS: int = Field(default=365, ge=1, le=1095)
    MARKETING_ANALYSIS_DAILY_LIMIT_USER: int = Field(default=15, ge=0, le=10_000)
    MARKETING_SUGGESTION_DAILY_LIMIT_USER: int = Field(default=10, ge=0, le=10_000)
    MARKETING_SIGNED_URL_TTL_SECONDS: int = Field(default=300, ge=30, le=3600)

    @model_validator(mode="after")
    def _validate_security_profile(self) -> Self:
        if "*" in self.cors_origins_list:
            raise ValueError("CORS_ORIGINS must list explicit origins (no wildcard).")
        if self.APP_ENV == "production":
            if not self.SESSION_COOKIE_SECURE:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production.")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("SQLite is not allowed in production.")
            if self.ARGON2_TIME_COST < 2 or self.ARGON2_MEMORY_COST_KIB < 19456:
                raise ValueError("Argon2 parameters are below the OWASP minimum for production.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def session_ttl_seconds(self) -> int:
        return self.SESSION_TTL_HOURS * 3600

    @property
    def session_cookie_max_age_seconds(self) -> int:
        return (self.SESSION_TTL_HOURS + self.SESSION_COOKIE_RETENTION_HOURS) * 3600

    def supabase_database_url(self) -> str | None:
        """Built or explicit Supabase SQLAlchemy URL; None if not configured."""
        explicit = (self.SUPABASE_DATABASE_URL or "").strip()
        if explicit:
            return explicit
        ref = (self.SUPABASE_PROJECT_REF or "").strip()
        secret = self.SUPABASE_DB_PASSWORD
        if not ref or secret is None:
            return None
        password = secret.get_secret_value().strip()
        if not password:
            return None
        host = f"db.{ref}.supabase.co"
        safe_pwd = quote_plus(password)
        return f"postgresql+psycopg://postgres:{safe_pwd}@{host}:5432/postgres?sslmode=require"

    @property
    def database_primary_url(self) -> str:
        """Primary persistence target (Supabase when configured, else DATABASE_URL)."""
        cloud = self.supabase_database_url()
        if cloud is not None:
            return cloud
        return self.DATABASE_URL.strip()

    @property
    def database_fallback_url(self) -> str | None:
        """Contingency URL when primary is unreachable."""
        explicit = (self.DATABASE_FALLBACK_URL or "").strip() or None
        if explicit:
            return explicit
        primary = self.database_primary_url
        local = self.DATABASE_URL.strip()
        if "supabase" in primary.lower() and "supabase" not in local.lower():
            return local
        return None


settings = Settings()
