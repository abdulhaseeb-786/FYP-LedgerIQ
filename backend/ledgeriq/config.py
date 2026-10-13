"""Runtime configuration.

Everything is overridable by environment variable so that a demonstration on a
different machine is a shell export rather than an edit.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .paths import default_storage


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERIQ_", env_file=".env", extra="ignore")

    storage_dir: Path = Field(default_factory=default_storage)
    database_url: str = ""
    taxonomy: str = "fifth_schedule"
    jurisdiction: str = "pakistan"

    # Vision is opt-out rather than opt-in: a scanned document should reach the
    # model by default. Disabled in tests and on machines with no GPU.
    allow_vision: bool = True
    vision_model: str = "echo840/MonkeyOCR"

    # The semantic matcher is worth about 100 MB of RAM and a few seconds of
    # start-up. Turning it off leaves the lexical matcher, which still works.
    semantic_matching: bool = True

    # Interactive API docs are a development convenience and an information
    # disclosure anywhere else, so they are off unless asked for.
    expose_docs: bool = False

    # Human-readable logs for a developer watching a terminal; JSON otherwise,
    # because that is what a support bundle gets parsed by.
    human_logs: bool = False

    # Where the desktop shell is served from. Nothing else may call the API
    # from a browser, which is what stops a malicious page reaching loopback.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Refuse to start bound beyond loopback without this. It is not a security
    # control by itself -- it is a deliberate acknowledgement that TLS and a
    # reverse proxy are now the operator's responsibility.
    allow_network_binding: bool = False

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def logs_dir(self) -> Path:
        return self.storage_dir / "logs"

    @property
    def licence_path(self) -> Path:
        return self.storage_dir / "licence.json"

    @property
    def uploads_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.storage_dir / "exports"

    @property
    def resolved_database_url(self) -> str:
        return self.database_url or f"sqlite:///{self.storage_dir / 'ledgeriq.db'}"

    def prepare(self) -> None:
        for directory in (self.storage_dir, self.uploads_dir, self.exports_dir, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def settings() -> Settings:
    resolved = Settings()
    resolved.prepare()
    return resolved
