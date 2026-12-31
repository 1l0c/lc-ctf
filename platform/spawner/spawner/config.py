"""Settings, read once from environment variables."""

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path


class ConfigError(RuntimeError):
    pass


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    token: str
    labs_dir: Path
    gateway_container: str = "ctf-gateway"
    port_min: int = 20000
    port_max: int = 20199
    # Explicit /24 per team network, carved out of this pool, so team networks do not use
    # Docker's default address pool (small, and shared by every Docker network on the host). Empty: let Docker choose.
    team_subnet_pool: str = "10.213.0.0/16"
    reconcile_interval: float = 20.0
    start_timeout: float = 120.0
    stop_timeout: float = 60.0
    docker_timeout: float = 30.0
    max_parallel_starts: int = 4
    max_lifetime_seconds: int = 86400
    docker_bin: str = "docker"

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.environ.get("CTF_SPAWNER_TOKEN", "")
        if len(token) < 16:
            raise ConfigError("CTF_SPAWNER_TOKEN must be set (at least 16 characters)")
        labs_dir = os.environ.get("CTF_LABS_DIR", "").strip()
        if not labs_dir:
            raise ConfigError("CTF_LABS_DIR must be set")
        settings = cls(
            token=token,
            labs_dir=Path(labs_dir).resolve(),
            gateway_container=os.environ.get("CTF_GATEWAY_CONTAINER", "ctf-gateway").strip()
            or "ctf-gateway",
            port_min=_int("CTF_PORT_MIN", 20000),
            port_max=_int("CTF_PORT_MAX", 20199),
            team_subnet_pool=os.environ.get("CTF_TEAM_SUBNET_POOL", "10.213.0.0/16").strip(),
            reconcile_interval=float(_int("CTF_RECONCILE_INTERVAL", 20)),
            start_timeout=float(_int("CTF_START_TIMEOUT", 120)),
            stop_timeout=float(_int("CTF_STOP_TIMEOUT", 60)),
            max_parallel_starts=_int("CTF_MAX_PARALLEL_STARTS", 4),
            docker_bin=os.environ.get("CTF_DOCKER_BIN", "docker").strip() or "docker",
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if not (1024 < self.port_min <= self.port_max <= 65535):
            raise ConfigError("invalid CTF_PORT_MIN/CTF_PORT_MAX")
        if not self.labs_dir.is_dir():
            raise ConfigError(f"CTF_LABS_DIR {self.labs_dir} is not a directory")
        if self.team_subnet_pool:
            try:
                net = ipaddress.ip_network(self.team_subnet_pool)
            except ValueError as exc:
                raise ConfigError(f"invalid CTF_TEAM_SUBNET_POOL: {exc}") from exc
            if net.version != 4 or net.prefixlen > 24:
                raise ConfigError("CTF_TEAM_SUBNET_POOL must be an IPv4 network of /24 or larger")
        if self.reconcile_interval <= 0:
            raise ConfigError("CTF_RECONCILE_INTERVAL must be positive")
