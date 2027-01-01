import ipaddress
import re
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

MonitorKind = Literal["ping", "tcp", "http", "dns", "tls", "snmp"]


def valid_hostname(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        if not value or len(value) > 253:
            return False
        labels = value.rstrip(".").split(".")
        pattern = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
        return all(pattern.fullmatch(label) is not None for label in labels)


class TargetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: MonitorKind
    address: str = Field(min_length=1, max_length=500)
    port: int | None = Field(default=None, ge=1, le=65535)
    interval_seconds: int = Field(default=30, ge=10, le=3600)
    group_name: str = Field(default="", max_length=80)
    enabled: bool = True
    maintenance_until: datetime | None = None

    @field_validator("name", "address")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be empty")
        return value

    @field_validator("maintenance_until")
    @classmethod
    def validate_maintenance(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("Maintenance time must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_target(self):
        if self.kind not in {"tcp", "tls", "snmp"} and self.port is not None:
            raise ValueError("Port is only valid for TCP, TLS and SNMP monitors")
        if self.kind == "tcp":
            if self.port is None:
                raise ValueError("A TCP monitor requires a port")
            if not valid_hostname(self.address):
                raise ValueError("TCP address must be an IP address or hostname, not a URL")
        elif self.kind == "snmp":
            if not valid_hostname(self.address):
                raise ValueError("SNMP address must be an IP or hostname")
            if self.port is None:
                self.port = 161
        elif self.kind == "tls":
            if not valid_hostname(self.address):
                raise ValueError("TLS address must be an IP or hostname")
            if self.port is None:
                self.port = 443
        elif self.kind == "http":
            parsed = urlsplit(self.address)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or not valid_hostname(parsed.hostname)
            ):
                raise ValueError("HTTP monitor address must be an http:// or https:// URL")
            if any(ord(char) < 32 or ord(char) == 127 for char in self.address):
                raise ValueError("Control characters are not allowed in URLs")
            if parsed.username is not None or parsed.password is not None:
                raise ValueError("Credentials must not be embedded in the monitored URL")
            try:
                _ = parsed.port
            except ValueError as exc:
                raise ValueError("HTTP URL contains an invalid port") from exc
        else:
            if not valid_hostname(self.address):
                raise ValueError("Address must be an IP address or hostname")
        return self


class UTCModel(BaseModel):
    # SQLite returns naive datetimes; all timestamps are written in UTC.
    @field_serializer(
        "created_at", "last_checked_at", "checked_at", "maintenance_until", check_fields=False
    )
    def serialize_utc(self, value: datetime | None):
        return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class TargetOut(UTCModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: str
    address: str
    port: int | None
    interval_seconds: int
    enabled: bool
    group_name: str
    maintenance_until: datetime | None
    status: str
    last_latency_ms: float | None
    last_message: str | None
    last_checked_at: datetime | None
    created_at: datetime


class CheckResultOut(UTCModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_id: int
    status: str
    latency_ms: float | None
    message: str
    checked_at: datetime


class AlertEventOut(UTCModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_id: int
    target_name: str
    kind: str
    message: str
    created_at: datetime


class TargetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: MonitorKind | None = None
    address: str | None = Field(default=None, min_length=1, max_length=500)
    port: int | None = Field(default=None, ge=1, le=65535)
    interval_seconds: int | None = Field(default=None, ge=10, le=3600)
    group_name: str | None = Field(default=None, max_length=80)
    enabled: bool | None = None
    maintenance_until: datetime | None = None


class DependencyUpdate(BaseModel):
    upstream_ids: list[int] = Field(max_length=100)
