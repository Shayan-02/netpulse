from ipaddress import ip_network
from urllib.parse import urlsplit

from pydantic import Field, model_validator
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
    password: str = Field(default="", repr=False)
    password_hash: str = Field(default="", repr=False)
    cookie_secure: bool = True
    session_ttl_seconds: int = 28800
    max_concurrent_checks: int = 10
    allowed_cidrs: str = ""
    webhook_url: str = Field(default="", repr=False)
    webhook_secret: str = Field(default="", repr=False)
    tls_warning_days: int = 14
    snmp_username: str = Field(default="", repr=False)
    snmp_auth_key: str = Field(default="", repr=False)
    snmp_priv_key: str = Field(default="", repr=False)
    poller_enabled: bool = True
    poll_interval_seconds: int = 5
    request_timeout_seconds: float = 3.0

    history_limit: int = 1000

    @model_validator(mode="after")
    def validate_security_and_intervals(self):
        if (
            self.auth_enabled
            and not self.password_hash
            and (
                len(self.password) < 16
                or self.password == "replace-this-with-a-long-random-password"
                or not self.password.isascii()
            )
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
        if self.password_hash and not self.password_hash.startswith("$argon2id$"):
            raise ValueError("NETPULSE_PASSWORD_HASH must be an Argon2id encoded hash")
        if not 1 <= self.max_concurrent_checks <= 50:
            raise ValueError("NETPULSE_MAX_CONCURRENT_CHECKS must be between 1 and 50")
        if not 60 <= self.session_ttl_seconds <= 86400:
            raise ValueError("Session TTL must be between 60 and 86400 seconds")
        for value in self.allowed_cidrs.split(","):
            if value.strip():
                ip_network(value.strip(), strict=True)
        if self.webhook_url:
            u = urlsplit(self.webhook_url)
            if u.scheme != "https" or not u.hostname or u.username or u.password:
                raise ValueError("Webhook URL must be HTTPS without embedded credentials")
        if any((self.snmp_username, self.snmp_auth_key, self.snmp_priv_key)) and not (
            self.allowed_cidrs
            and self.snmp_username
            and len(self.snmp_auth_key) >= 8
            and len(self.snmp_priv_key) >= 8
        ):
            raise ValueError("SNMPv3 requires explicit scope, username and auth/privacy keys")
        if not 1 <= self.tls_warning_days <= 365:
            raise ValueError("TLS warning threshold must be 1–365 days")
        return self
