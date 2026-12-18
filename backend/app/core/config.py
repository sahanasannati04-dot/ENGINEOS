from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

class Settings(BaseSettings):
    app_name: str = "AI Software Engineering Agent Platform"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = True

    database_url: str = ""
    postgres_password: str = ""

    jwt_secret_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_models: str = ""
    gemini_timeout_ms: int = 20000
    gemini_max_retries: int = 2

    redis_host: str = "127.0.0.1"
    redis_port: int = 6379
    redis_database: int = 0
    redis_password: str = ""
    redis_ssl: bool = False

    cors_origins: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000"
    )

    @property
    def allowed_cors_origins(self) -> list[str]:
        return list(dict.fromkeys(
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ))

    @model_validator(mode="after")
    def validate_production_settings(self):
        if not self.gemini_model.strip():
            raise ValueError("Gemini model is required.")
        if not 1000 <= self.gemini_timeout_ms <= 60000:
            raise ValueError("Invalid Gemini timeout.")
        if not 0 <= self.gemini_max_retries <= 3:
            raise ValueError("Invalid Gemini retry limit.")
        if len(self.gemini_fallback_models.split(",")) > 4:
            raise ValueError("Too many Gemini fallback models.")

        self.environment = (
            self.environment.strip().lower()
        )

        if self.environment not in {
            "development",
            "test",
            "testing",
            "staging",
            "production",
        }:
            raise ValueError(
                "Invalid application environment."
            )

        if self.environment not in {
            "production",
            "staging",
        }:
            return self

        if self.debug:
            raise ValueError(
                "Debug must be disabled in production."
            )

        try:
            database = make_url(self.database_url)

            valid_database = (
                database.drivername in {
                    "postgresql",
                    "postgresql+psycopg",
                }
                and bool(database.host)
                and bool(database.username)
                and bool(database.database)
            )

        except Exception:
            valid_database = False

        if not valid_database:
            raise ValueError(
                "A valid PostgreSQL URL is required."
            )

        if not (
            self.postgres_password.strip()
            or database.password
        ):
            raise ValueError(
                "PostgreSQL authentication is required."
            )

        secret = self.jwt_secret_key.strip()

        if (
            len(secret) < 32
            or len(set(secret)) < 8
            or any(
                marker in secret.lower()
                for marker in (
                    "changeme",
                    "change-me",
                    "your-secret",
                    "ci-only",
                )
            )
        ):
            raise ValueError(
                "A strong production JWT secret is required."
            )

        if not self.gemini_api_key.strip():
            raise ValueError(
                "Gemini API key is required."
            )

        if not self.redis_host.strip():
            raise ValueError(
                "Redis host is required."
            )

        if not 1 <= self.redis_port <= 65535:
            raise ValueError(
                "Invalid Redis port."
            )

        if self.redis_database < 0:
            raise ValueError(
                "Invalid Redis database."
            )

        if not self.redis_password.strip():
            raise ValueError(
                "Redis authentication is required."
            )

        origins = self.allowed_cors_origins

        if not origins:
            raise ValueError(
                "Explicit HTTPS CORS origins are required."
            )

        for origin in origins:
            try:
                parsed = urlsplit(origin)
                port = parsed.port

                valid_origin = (
                    parsed.scheme == "https"
                    and bool(parsed.hostname)
                    and parsed.username is None
                    and parsed.password is None
                    and not parsed.path
                    and not parsed.query
                    and not parsed.fragment
                    and "*" not in origin
                    and "?" not in origin
                    and "#" not in origin
                    and "\\" not in origin
                    and not any(
                        char.isspace()
                        for char in origin
                    )
                    and (
                        port is None
                        or 1 <= port <= 65535
                    )
                )

            except ValueError:
                valid_origin = False

            if not valid_origin:
                raise ValueError(
                    "Production requires valid HTTPS "
                    "CORS origins without paths."
                )

        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

@lru_cache
def get_settings() -> Settings:
    return Settings()