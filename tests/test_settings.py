from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from dros.settings import load_settings


def test_load_settings_reads_web_host_and_port(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        """
sysRoot: /tmp/sysroot
web:
  host: 0.0.0.0
  port: 8765
""".strip()
    )

    settings = load_settings(settings_file)

    assert settings.sys_root == Path("/tmp/sysroot")
    assert settings.web.host == "0.0.0.0"
    assert settings.web.port == 8765


def test_load_settings_reads_web_auth_database_path(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.yaml"
    auth_db = tmp_path / "auth.sqlite3"
    settings_file.write_text(
        f"""
web:
  authDb: {auth_db}
""".strip()
    )

    settings = load_settings(settings_file)

    assert settings.web.auth_db == auth_db


def test_load_settings_reads_readonly_monitor_cidrs(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        """
web:
  readonlyMonitor:
    enabled: true
    allowCidrs:
      - 192.0.2.0/24
      - 2001:db8::/32
    trustedProxyCidrs:
      - 127.0.0.1/32
""".strip()
    )

    settings = load_settings(settings_file)

    assert settings.web.readonly_monitor.enabled is True
    assert settings.web.readonly_monitor.allow_cidrs == ["192.0.2.0/24", "2001:db8::/32"]
    assert settings.web.readonly_monitor.trusted_proxy_cidrs == ["127.0.0.1/32"]


def test_load_settings_rejects_invalid_readonly_monitor_cidr(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        """
web:
  readonlyMonitor:
    enabled: true
    allowCidrs:
      - not-a-cidr
""".strip()
    )

    with pytest.raises(ValidationError):
        load_settings(settings_file)
