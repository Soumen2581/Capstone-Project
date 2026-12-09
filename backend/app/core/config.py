"""Application configuration.

All configuration enters the process here and nowhere else. Business logic reads a
``Settings`` instance rather than the environment, which keeps configuration out of the
domain and makes tests able to construct alternative settings without patching os.environ.

Provider credentials are held as ``SecretStr`` so that repr/str, log rendering, and
accidental model serialisation emit ``**********`` instead of the key.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "staging", "production"]
AuthMode = Literal["off", "header", "google", "supabase"]
DatabaseSslMode = Literal["disable", "require", "verify-ca", "verify-full"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Repo root first, then cwd, so tools run from backend/ (alembic, pytest) read
        # the same .env as a process started from the repo root. Later files win.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- Application ----
    app_name: str = "Agent Mesh"
    environment: Environment = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # ---- Auth foundations (Universal Office Sprint 9) ----
    # ``off`` — resolve a default operator (dev/tests); still stamps ownership.
    # ``header`` — require X-Operator-Id or Bearer.
    # ``google`` — require a legacy server-issued Agent Mesh session.
    # ``supabase`` — require a Supabase access token verified against the project's JWKS.
    # Production forbids ``off`` (see ``_production_invariants``).
    auth_mode: AuthMode = "header"
    # Used when auth_mode=off and no identity header is present.
    dev_operator_id: str = "operator"

    # ---- Abuse protection (Universal Office Sprint 10) ----
    # Per-operator request rate on mutating routes. ``memory`` is for hermetic tests.
    rate_limit_enabled: bool = True
    rate_limit_backend: Literal["redis", "memory"] = "redis"
    rate_limit_requests: int = Field(default=60, ge=1, le=10_000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=86_400)
    # Soft rolling spend cap across an operator's workflows. None = unlimited.
    operator_budget_usd: float | None = Field(default=None, gt=0, le=1_000_000)
    operator_budget_window_hours: int = Field(default=24, ge=1, le=168)

    # ---- Logging ----
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["console", "json"] = "console"

    # ---- Dependencies ----
    database_url: str = "postgresql+asyncpg://agentorch:agentorch@localhost:5432/agentorch"
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=50)
    database_pool_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    database_pool_recycle_seconds: int = Field(default=1_800, ge=-1, le=86_400)
    database_ssl_mode: DatabaseSslMode = "disable"
    database_ssl_ca_file: str | None = None
    redis_url: str = "redis://localhost:6379/0"

    # ---- Agent registry ----
    # Re-seed built-in agent definitions at startup. Safe by default because seeding is
    # an idempotent upsert; disable in production (enforced) so the registry changes only
    # by deliberate migration.
    seed_agents_on_startup: bool = True

    # ---- Orchestration ----
    # Use a model to decide which capabilities a request needs. Falls back to
    # heuristics automatically on any failure; set false to avoid the extra call.
    use_llm_capability_analysis: bool = True
    # Upper bound on agents executing at once within one workflow. Bounded so a wide
    # workflow cannot exhaust provider connections or trip a rate limit that would fail
    # every branch together.
    max_parallel_agents: int = Field(default=4, ge=1, le=32)
    # How many times a downstream verdict may send work back upstream. A coding agent
    # and a testing agent can disagree indefinitely, and each round costs money.
    max_repair_cycles: int = Field(default=1, ge=0, le=5)
    # Requeue persisted PENDING/RUNNING workflows when this API process starts. This is
    # correct for the project's single-runner deployment. Disable it before running
    # multiple API replicas unless a database lease or external worker queue is added.
    recover_interrupted_workflows: bool = True

    # ---- Generative teams (Level 3) ----
    # A meta-planner designs a bespoke team of specialist agents per request. Hard cap on
    # team size keeps a generated plan from spawning an unbounded, unaffordable roster.
    generative_max_agents: int = Field(default=4, ge=2, le=4)
    # Per-run spend ceiling for a generative task when the caller sets none. The engine
    # enforces it as the workflow budget, and each agent gets an equal slice as its own
    # hard cap, so cost is bounded by construction.
    generative_default_budget_usd: float = Field(default=0.50, gt=0, le=100.0)

    # ---- HTTP ----
    # NoDecode disables pydantic-settings' automatic JSON decoding of complex types.
    # Without it, a plain `CORS_ALLOW_ORIGINS=http://localhost:3000` is rejected as
    # malformed JSON before the validator below ever runs.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    # Host header allow-list for TrustedHostMiddleware (production).
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1"]
    )

    # ---- Provider credentials (backend only; never exposed to clients) ----
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None
    xai_api_key: SecretStr | None = None
    deepseek_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    moonshot_api_key: SecretStr | None = None
    cohere_api_key: SecretStr | None = None
    perplexity_api_key: SecretStr | None = None
    together_api_key: SecretStr | None = None
    qwen_api_key: SecretStr | None = None
    # Accept HF_TOKEN (Hub default) or HUGGINGFACE_API_KEY.
    huggingface_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("HUGGINGFACE_API_KEY", "HF_TOKEN", "huggingface_api_key"),
    )

    # Symmetric key for encrypting Settings-managed provider credentials at rest.
    # Required in production. Development falls back to a derived key (see service).
    encryption_key: SecretStr | None = None

    # HS256 secret for Authorization: Bearer JWTs (``sub`` = operator id).
    # Required in production. Development derives a stable fallback when unset
    # (see identity._secret) so local signup/login works after copying .env.example.
    jwt_secret: SecretStr | None = None
    jwt_audience: str | None = None
    jwt_issuer: str | None = None
    # Hours a Google session JWT stays valid. Logout bumps the user's session version
    # so outstanding tokens stop working before this expiry.
    session_ttl_hours: int = Field(default=12, ge=1, le=168)

    # Google OAuth client ID (audience). The client secret is not used: the browser
    # obtains an ID token and the API verifies it. Never put a client secret here.
    google_client_id: str | None = None

    # Supabase Auth access-token verification. Issuer and JWKS URL derive from the
    # project URL unless explicitly supplied (useful for local Supabase and tests).
    supabase_url: str | None = None
    supabase_jwt_issuer: str | None = None
    supabase_jwks_url: str | None = None
    supabase_jwt_audience: str = "authenticated"
    # Where generated files are stored. The download API checks ownership and never
    # returns this path to clients.
    artifact_dir: str = "data/artifacts"

    # ---- MCP / harness / LangChain / LangSmith (upgrade flags; all optional) ----
    # When false, MCP routes and client manager stay inert so Demo Mode / CI need no
    # MCP servers. See docs/upgrade/MCP_HARNESS_AUDIT.md.
    mcp_enabled: bool = False
    # Absolute or repo-relative allowlist of stdio command basenames (comma-separated).
    # Empty means stdio transports are refused until an allowlist is configured.
    mcp_stdio_allowlist: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Default timeout for a single MCP tool call (seconds).
    mcp_tool_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    # Wrap AgentExecutor with harness context assembly / tool ACL bookkeeping.
    harness_enabled: bool = True
    # Optional LangChain execution path for a single agent attempt. The DAG engine
    # remains the only workflow scheduler. Beta LangChain MCP APIs stay behind this flag.
    langchain_executor_enabled: bool = False
    # LangSmith observability. Tracing is a no-op unless enabled AND a key is present.
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "agent-office-local"
    langsmith_endpoint: str = "https://api.smith.langchain.com"

    @field_validator("cors_allow_origins", "allowed_hosts", "mcp_stdio_allowlist", mode="before")
    @classmethod
    def _split_csv_list(cls, value: object) -> object:
        """Accept a comma-separated string so `.env` files stay readable."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("operator_budget_usd", mode="before")
    @classmethod
    def _blank_budget_is_unlimited(cls, value: object) -> object:
        """``OPERATOR_BUDGET_USD=`` in a copied `.env.example` means no cap."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "database_ssl_ca_file",
        "supabase_url",
        "supabase_jwt_issuer",
        "supabase_jwks_url",
        mode="before",
    )
    @classmethod
    def _blank_optional_string_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalise_database_url(cls, value: object) -> object:
        """Accept a managed ``postgres(ql)://`` URL and target the asyncpg driver.

        Managed hosts hand out ``postgres://`` or ``postgresql://`` connection strings,
        but the async stack needs ``postgresql+asyncpg://``. A libpq-only ``sslmode``
        query parameter is removed because asyncpg receives TLS configuration through
        ``DATABASE_SSL_MODE`` and ``DATABASE_SSL_CA_FILE`` instead.
        """
        if not isinstance(value, str) or not value:
            return value
        url = value
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        if "?" in url:
            base, _, query = url.partition("?")
            kept = "&".join(
                part
                for part in query.split("&")
                if part and not part.lower().startswith("sslmode=")
            )
            url = base + (f"?{kept}" if kept else "")
        return url

    @model_validator(mode="after")
    def _production_invariants(self) -> Settings:
        """Fail fast on misconfigured production rather than serving insecure defaults."""
        if not self.is_production:
            return self

        errors: list[str] = []
        if self.auth_mode == "off":
            errors.append(
                "AUTH_MODE=off is forbidden in production (use header, google, or supabase)"
            )
        if self.auth_mode == "google" and not (self.google_client_id or "").strip():
            errors.append("GOOGLE_CLIENT_ID is required when AUTH_MODE=google")
        if self.auth_mode == "supabase" and not (self.supabase_url or "").strip():
            errors.append("SUPABASE_URL is required when AUTH_MODE=supabase")
        if (
            self.auth_mode == "supabase"
            and self.supabase_url
            and not self.supabase_url.startswith("https://")
        ):
            errors.append("SUPABASE_URL must use HTTPS in production")
        if self.auth_mode == "supabase" and not self.supabase_jwt_audience.strip():
            errors.append("SUPABASE_JWT_AUDIENCE is required when AUTH_MODE=supabase")
        if self.auth_mode == "supabase" and self.database_ssl_mode == "disable":
            errors.append("DATABASE_SSL_MODE must require TLS when AUTH_MODE=supabase")
        if self.debug:
            errors.append("DEBUG must be false in production")
        if self.seed_agents_on_startup:
            errors.append("SEED_AGENTS_ON_STARTUP must be false in production")
        key = self.encryption_key.get_secret_value() if self.encryption_key is not None else ""
        if not key.strip():
            errors.append("ENCRYPTION_KEY is required in production")
        jwt = self.jwt_secret.get_secret_value() if self.jwt_secret is not None else ""
        if self.auth_mode != "supabase" and not jwt.strip():
            errors.append("JWT_SECRET is required in production")
        if not self.cors_allow_origins:
            errors.append("CORS_ALLOW_ORIGINS must list at least one origin in production")
        if any(origin.strip() == "*" for origin in self.cors_allow_origins):
            errors.append("CORS_ALLOW_ORIGINS must not include '*' in production")
        if not self.allowed_hosts:
            errors.append("ALLOWED_HOSTS must list at least one host in production")
        if any(host.strip() == "*" for host in self.allowed_hosts):
            errors.append("ALLOWED_HOSTS must not include '*' in production")
        if errors:
            raise ValueError("; ".join(errors))
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def effective_supabase_issuer(self) -> str | None:
        if self.supabase_jwt_issuer:
            return self.supabase_jwt_issuer.rstrip("/")
        if self.supabase_url:
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return None

    @property
    def effective_supabase_jwks_url(self) -> str | None:
        if self.supabase_jwks_url:
            return self.supabase_jwks_url
        issuer = self.effective_supabase_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else None

    def configured_providers(self) -> list[str]:
        """Names of providers that have a credential present.

        Reports *which* providers are usable without revealing any key material, so
        startup logs and operator tooling can show configuration state safely.
        """
        candidates = {
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "google": self.google_api_key,
            "xai": self.xai_api_key,
            "deepseek": self.deepseek_api_key,
            "mistral": self.mistral_api_key,
            "openrouter": self.openrouter_api_key,
            "groq": self.groq_api_key,
            "moonshot": self.moonshot_api_key,
            "cohere": self.cohere_api_key,
            "perplexity": self.perplexity_api_key,
            "together": self.together_api_key,
            "qwen": self.qwen_api_key,
            "huggingface": self.huggingface_api_key,
        }
        return sorted(name for name, key in candidates.items() if key and key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
