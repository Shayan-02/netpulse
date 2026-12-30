from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NETPULSE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./data/netpulse.db"
    auth_enabled: bool = False
    username: str = "admin"
    password: str = ""
    poller_enabled: bool = True
    poll_interval_seconds: int = 5
    request_timeout_seconds: float = 3.0

    history_limit: int = 1000

    @model_validator(mode="after")
    def validate_security_and_intervals(self):
        if self.auth_enabled and (
            len(self.password) < 16
            or self.password == "replace-this-with-a-long-random-password"
            or not self.password.isascii()
        ):
            raise ValueError(
                "Use a unique ASCII password of at least 16 characters when auth is enabled"
            )
        if not 1 <= self.poll_interval_seconds <= 3600:
            raise ValueError("NETPULSE_POLL_INTERVAL_SECONDS must be between 1 and 3600")
        if not 0.2 <= self.request_timeout_seconds <= 60:
            raise ValueError("NETPULSE_REQUEST_TIMEOUT_SECONDS must be between 0.2 and 60")
        if not self.username.strip() or not self.username.isascii() or ":" in self.username:
            raise ValueError("NETPULSE_USERNAME must be nonempty ASCII without a colon")
        if not 10 <= self.history_limit <= 100_000:
            raise ValueError("NETPULSE_HISTORY_LIMIT must be between 10 and 100000")
        return self
