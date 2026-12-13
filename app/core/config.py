from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Stock Analytics"
    app_env: str = "local"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "stock_analytics"
    postgres_user: str = "stock_analytics"
    postgres_password: SecretStr = SecretStr("")
    moex_base_url: str = "http://127.0.0.1:8080/iss"
    moex_mode: Literal["live", "mock"] = "mock"
    moex_ca_file: Path | None = None
    moex_connect_timeout: float = Field(default=3, gt=0, le=3)
    moex_read_timeout: float = Field(default=10, gt=0, le=10)
    moex_operation_timeout: float = Field(default=60, gt=0, le=60)
    moex_request_interval: float = Field(default=1, ge=0, allow_inf_nan=False)
    moex_max_retries: int = Field(default=2, ge=0, le=2)
    moex_max_pages: int = Field(default=20, ge=1, le=20)
    moex_catalog_ttl: float = Field(default=3600, ge=0, allow_inf_nan=False)
    moex_sync_ttl: float = Field(default=900, ge=0, allow_inf_nan=False)
    moex_sync_cache_size: int = Field(default=256, ge=1, le=256)
    moex_sync_max_days: int = Field(default=366, ge=1, le=366)

    @field_validator("moex_ca_file", mode="before")
    @classmethod
    def empty_ca_file(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_moex(self):
        url = urlsplit(self.moex_base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or any(char.isspace() for char in self.moex_base_url)
        ):
            raise ValueError("Invalid MOEX base URL")
        if self.moex_mode == "live":
            if self.moex_request_interval < 1:
                raise ValueError("Live MOEX request interval must be at least one second")
            if self.moex_base_url.rstrip("/") != "https://iss.moex.com/iss":
                raise ValueError("Live MOEX must use the official HTTPS ISS endpoint")
        else:
            host = url.hostname
            try:
                local = ip_address(host).is_loopback
            except ValueError:
                local = host in {"localhost", "wiremock"}
            if not local or not url.port:
                raise ValueError("Mock MOEX requires a local mock host with an explicit port")
        return self

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
