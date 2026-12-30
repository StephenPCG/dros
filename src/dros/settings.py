from __future__ import annotations

import ipaddress
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_SETTINGS_PATH = Path("/etc/dros/settings.yaml")

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _validate_cidrs(values: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in values:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"CIDR entry must be a non-empty string: {raw!r}")
        net = ipaddress.ip_network(raw.strip(), strict=False)
        normalized.append(str(net))
    return normalized


class ReadonlyMonitorSettings(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    enabled: bool = False
    allow_cidrs: list[str] = Field(default_factory=list, alias="allowCidrs")
    trusted_proxy_cidrs: list[str] = Field(
        default_factory=lambda: ["127.0.0.1/32", "::1/128"],
        alias="trustedProxyCidrs",
    )

    @field_validator("allow_cidrs", "trusted_proxy_cidrs")
    @classmethod
    def _validate_networks(cls, value: list[str]) -> list[str]:
        return _validate_cidrs(value)

    def allow_networks(self) -> list[IPNetwork]:
        return [ipaddress.ip_network(item, strict=False) for item in self.allow_cidrs]

    def trusted_proxy_networks(self) -> list[IPNetwork]:
        return [ipaddress.ip_network(item, strict=False) for item in self.trusted_proxy_cidrs]


class DrosPaths(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    source: Path = Path("/opt/dros")
    configs: Path | list[Path] = Path("/opt/gateway/configs")
    logs: Path = Path("/opt/gateway/logs")
    run: Path = Path("/opt/gateway/run")
    containers: Path = Path("/opt/gateway/containers")

    def config_dirs(self) -> list[Path]:
        if isinstance(self.configs, list):
            return [Path(path) for path in self.configs]
        return [Path(self.configs)]


class DaemonSettings(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    socket_path: Path = Field(Path("/opt/gateway/run/drosd.sock"), alias="socketPath")


class WebSettings(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    host: str = "127.0.0.1"
    port: int = 8765
    static_dir: Path | None = Field(None, alias="staticDir")
    auth_db: Path | None = Field(None, alias="authDb")
    readonly_monitor: ReadonlyMonitorSettings = Field(
        default_factory=ReadonlyMonitorSettings,
        alias="readonlyMonitor",
    )


class DrosSettings(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    sys_root: Path = Field(Path("/"), alias="sysRoot")
    paths: DrosPaths = Field(default_factory=DrosPaths)
    daemon: DaemonSettings = Field(default_factory=DaemonSettings)
    web: WebSettings = Field(default_factory=WebSettings)


def load_settings(path: Path | str | None = None) -> DrosSettings:
    if path is None:
        return DrosSettings()

    settings_path = Path(path)
    with settings_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    if not isinstance(data, dict):
        raise ValueError(f"settings file must contain a mapping: {settings_path}")

    return DrosSettings.model_validate(data)
