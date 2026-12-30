import pytest
from pydantic import ValidationError

from netpulse.schemas import TargetCreate, valid_hostname


def test_valid_hostnames_and_addresses():
    assert valid_hostname("192.168.1.1")
    assert valid_hostname("router.local")
    assert valid_hostname("host-01.example.test")
    assert not valid_hostname("bad host")
    assert not valid_hostname("https://example.test")


def test_tcp_requires_port():
    with pytest.raises(ValidationError):
        TargetCreate(name="Database", kind="tcp", address="db.internal")


def test_http_requires_http_url_and_rejects_embedded_credentials():
    with pytest.raises(ValidationError):
        TargetCreate(name="Site", kind="http", address="ftp://example.test")
    with pytest.raises(ValidationError):
        TargetCreate(name="Site", kind="http", address="https://user:pass@example.test")


def test_non_tcp_monitor_rejects_port():
    with pytest.raises(ValidationError):
        TargetCreate(name="Router", kind="ping", address="192.168.1.1", port=22)


def test_interval_is_bounded():
    with pytest.raises(ValidationError):
        TargetCreate(name="Router", kind="ping", address="192.168.1.1", interval_seconds=1)
