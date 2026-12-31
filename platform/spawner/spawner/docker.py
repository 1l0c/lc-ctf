"""Thin async wrapper around the docker CLI.

Every command is an argument list passed to ``asyncio.create_subprocess_exec``; nothing ever
goes through a shell. Each command runs in its own process group so that a timeout kills the
docker CLI together with the compose plugin it spawned.
"""

import asyncio
import json
import logging
import os
import re
import signal
from dataclasses import dataclass, field

log = logging.getLogger("spawner.docker")

MANAGED_BY = "ctf-spawner"
LABEL_MANAGED = "ctf.managed-by"
LABEL_KIND = "ctf.kind"
LABEL_LAB = "ctf.lab"
LABEL_TEAM = "ctf.team"
LABEL_PORT = "ctf.port"
LABEL_EXPIRES = "ctf.expires-at"
LABEL_CREATED = "ctf.created-at"
LABEL_LABS_DIR = "ctf.labs-dir"
LABEL_PROJECT = "ctf.project"

COMPOSE_PROJECT = "com.docker.compose.project"
COMPOSE_SERVICE = "com.docker.compose.service"
COMPOSE_CONFIG_FILES = "com.docker.compose.project.config_files"

PROJECT_RE = re.compile(r"^ctf-([a-z0-9][a-z0-9-]*)-t([0-9]{1,10})\Z")
TEAM_NETWORK_RE = re.compile(r"^ctf-team-([0-9]{1,10})\Z")
ALIAS_RE = re.compile(r"^p([0-9]{4,5})\Z")

# Environment variables passed through from the spawner to the docker CLI. Everything else
# (in particular CTF_SPAWNER_TOKEN) is withheld so a lab compose file cannot interpolate it.
PASSTHROUGH_ENV = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CERT_PATH",
                   "DOCKER_TLS_VERIFY", "DOCKER_CONTEXT", "TMPDIR", "LANG",
                   # Model-provider keys for the AI labs' llm-proxy sidecar (interpolated into the
                   # lab compose file). Labs that do not use them ignore them.
                   "GROQ_API_KEY", "NVIDIA_API_KEY", "GITHUB_TOKEN", "OPENROUTER_API_KEY")


class DockerError(RuntimeError):
    def __init__(self, args: list[str], returncode: int | None, stderr: str):
        self.cmd = args
        self.returncode = returncode
        self.stderr = stderr
        what = "timed out" if returncode is None else f"exited with {returncode}"
        super().__init__(f"{' '.join(args[:4])} ... {what}: {stderr.strip()[-500:]}")


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class Lease:
    """One running (or starting) instance, stored as labels on a Docker volume.

    Volume labels are immutable, so an extension creates a new lease volume and removes the
    old one; when two leases exist for one project the later expiry wins.
    """

    name: str
    lab: str
    team_id: int
    port: int
    expires_at: float
    created_at: float
    labs_dir: str = ""  # CTF_LABS_DIR of the spawner that owns it

    @property
    def project(self) -> str:
        return project_name(self.lab, self.team_id)


@dataclass(frozen=True)
class Container:
    id: str
    name: str
    project: str
    service: str
    status: str  # created | running | exited | dead | ...
    health: str  # healthy | unhealthy | starting | "" (no healthcheck)
    config_files: str
    networks: dict[str, list[str]] = field(default_factory=dict)  # network -> aliases

    @property
    def ports(self) -> set[int]:
        out = set()
        for aliases in self.networks.values():
            for alias in aliases:
                m = ALIAS_RE.match(alias)
                if m:
                    out.add(int(m.group(1)))
        return out


@dataclass(frozen=True)
class Network:
    id: str
    name: str
    labels: dict[str, str]
    subnets: list[str]
    containers: list[str]  # container names


def project_name(lab: str, team_id: int) -> str:
    return f"ctf-{lab}-t{team_id}"


def team_network_name(team_id: int) -> str:
    return f"ctf-team-{team_id}"


def parse_project(project: str) -> tuple[str, int] | None:
    m = PROJECT_RE.match(project)
    if not m:
        return None
    return m.group(1), int(m.group(2))


class DockerCLI:
    def __init__(self, docker_bin: str = "docker", timeout: float = 30.0):
        self.docker_bin = docker_bin
        self.timeout = timeout
        self.base_env = {k: os.environ[k] for k in PASSTHROUGH_ENV if k in os.environ}

    async def run(self, args: list[str], *, env: dict[str, str] | None = None,
                  timeout: float | None = None, check: bool = True) -> Result:
        full = [self.docker_bin, *args]
        proc_env = dict(self.base_env)
        if env:
            proc_env.update(env)
        proc = await asyncio.create_subprocess_exec(
            *full, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=proc_env, start_new_session=True)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout or self.timeout)
        except TimeoutError:
            await self._kill(proc)
            raise DockerError(full, None, "timeout") from None
        except asyncio.CancelledError:
            await self._kill(proc)
            raise
        res = Result(proc.returncode or 0, out.decode(errors="replace"),
                     err.decode(errors="replace"))
        if check and res.returncode != 0:
            raise DockerError(full, res.returncode, res.stderr or res.stdout)
        return res

    @staticmethod
    async def _kill(proc) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()

    # ---------------------------------------------------------------- leases (volumes)

    async def list_leases(self) -> tuple[list[Lease], list[str]]:
        """Return the valid leases and the names of malformed lease volumes."""
        res = await self.run(["volume", "ls", "-q", "--filter", f"label={LABEL_MANAGED}={MANAGED_BY}",
                              "--filter", f"label={LABEL_KIND}=lease"])
        names = res.stdout.split()
        if not names:
            return [], []
        res = await self.run(["volume", "inspect", *names], check=False)
        leases, malformed = [], []
        for vol in _json_list(res.stdout):
            name = vol.get("Name", "")
            lease = lease_from_labels(name, vol.get("Labels") or {})
            if lease is not None:
                leases.append(lease)
            elif name.startswith("ctf-lease-"):
                log.warning("malformed lease volume %s", name)
                malformed.append(name)
        return leases, malformed

    async def create_lease(self, lease: Lease) -> None:
        labels = {
            LABEL_MANAGED: MANAGED_BY, LABEL_KIND: "lease", LABEL_LAB: lease.lab,
            LABEL_TEAM: str(lease.team_id), LABEL_PORT: str(lease.port),
            LABEL_EXPIRES: f"{lease.expires_at:.3f}", LABEL_CREATED: f"{lease.created_at:.3f}",
            LABEL_PROJECT: lease.project, LABEL_LABS_DIR: lease.labs_dir,
        }
        args = ["volume", "create"]
        for k, v in labels.items():
            args += ["--label", f"{k}={v}"]
        args.append(lease.name)
        await self.run(args)

    async def remove_volume(self, name: str) -> None:
        if not name.startswith("ctf-"):
            raise ValueError(f"refusing to remove volume without ctf- prefix: {name}")
        res = await self.run(["volume", "rm", "-f", name], check=False)
        if res.returncode != 0 and "no such volume" not in res.stderr.lower():
            raise DockerError(["volume", "rm", name], res.returncode, res.stderr)

    # ---------------------------------------------------------------- containers

    async def list_project_containers(self, labs_dir: str,
                                      project: str | None = None) -> list[Container]:
        """Containers of Compose projects named ctf-<slug>-t<id> started from ``labs_dir``."""
        flt = f"label={COMPOSE_PROJECT}" + (f"={project}" if project else "")
        res = await self.run(["ps", "-a", "-q", "--no-trunc", "--filter", flt])
        ids = res.stdout.split()
        if not ids:
            return []
        res = await self.run(["inspect", "--type", "container", *ids], check=False)
        prefix = labs_dir.rstrip("/") + "/"
        out = []
        for c in _json_list(res.stdout):
            labels = (c.get("Config") or {}).get("Labels") or {}
            project = labels.get(COMPOSE_PROJECT, "")
            config_files = labels.get(COMPOSE_CONFIG_FILES, "")
            if not PROJECT_RE.match(project):
                continue
            if not config_files.startswith(prefix):
                continue  # not started by a spawner using this labs dir: never touch it
            state = c.get("State") or {}
            nets = (c.get("NetworkSettings") or {}).get("Networks") or {}
            out.append(Container(
                id=c.get("Id", ""), name=(c.get("Name") or "").lstrip("/"), project=project,
                service=labels.get(COMPOSE_SERVICE, ""), status=state.get("Status", ""),
                health=((state.get("Health") or {}).get("Status") or ""),
                config_files=config_files,
                networks={n: list(v.get("Aliases") or []) + list(v.get("DNSNames") or [])
                          for n, v in nets.items()},
            ))
        return out

    async def container_networks(self, name: str) -> list[str] | None:
        res = await self.run(["inspect", "--type", "container", name], check=False)
        data = _json_list(res.stdout)
        if res.returncode != 0 or not data:
            return None
        return list(((data[0].get("NetworkSettings") or {}).get("Networks") or {}).keys())

    # ---------------------------------------------------------------- compose

    async def compose_up(self, project: str, compose_file: str, env: dict[str, str],
                         timeout: float) -> Result:
        return await self.run(["compose", "-p", project, "-f", compose_file, "up", "-d",
                               "--no-build", "--pull", "never", "--wait"],
                              env=env, timeout=timeout)

    async def compose_down(self, project: str, compose_file: str | None, env: dict[str, str],
                           timeout: float) -> Result:
        if not project.startswith("ctf-"):
            raise ValueError(f"refusing to touch project without ctf- prefix: {project}")
        args = ["compose", "-p", project]
        if compose_file:
            args += ["-f", compose_file]
        args += ["down", "-v", "--remove-orphans", "--timeout", "3"]
        return await self.run(args, env=env, timeout=timeout)

    async def remove_containers(self, ids: list[str]) -> None:
        if ids:
            await self.run(["rm", "-f", "-v", *ids], check=False)

    # ---------------------------------------------------------------- networks

    async def list_networks(self, managed_only: bool) -> list[Network]:
        args = ["network", "ls", "-q", "--no-trunc"]
        if managed_only:
            args += ["--filter", f"label={LABEL_MANAGED}={MANAGED_BY}"]
        res = await self.run(args)
        ids = res.stdout.split()
        if not ids:
            return []
        res = await self.run(["network", "inspect", *ids], check=False)
        out = []
        for n in _json_list(res.stdout):
            out.append(Network(
                id=n.get("Id", ""), name=n.get("Name", ""), labels=n.get("Labels") or {},
                subnets=[c.get("Subnet") for c in ((n.get("IPAM") or {}).get("Config") or [])
                         if c.get("Subnet")],
                containers=[v.get("Name", "") for v in (n.get("Containers") or {}).values()],
            ))
        return out

    async def create_team_network(self, name: str, team_id: int, subnet: str | None) -> None:
        args = ["network", "create", "--driver", "bridge", "--internal",
                # No address on the host side of the bridge: containers cannot reach host services.
                "--opt", "com.docker.network.bridge.inhibit_ipv4=true",
                "--label", f"{LABEL_MANAGED}={MANAGED_BY}", "--label", f"{LABEL_KIND}=team-network",
                "--label", f"{LABEL_TEAM}={team_id}"]
        if subnet:
            args += ["--subnet", subnet]
        args.append(name)
        await self.run(args)

    async def network_connect(self, network: str, container: str) -> None:
        res = await self.run(["network", "connect", network, container], check=False)
        if res.returncode != 0 and "already exists" not in res.stderr:
            raise DockerError(["network", "connect", network, container], res.returncode, res.stderr)

    async def network_disconnect(self, network: str, container: str) -> None:
        await self.run(["network", "disconnect", "-f", network, container], check=False)

    async def network_remove(self, name: str) -> bool:
        if not name.startswith("ctf-"):
            raise ValueError(f"refusing to remove network without ctf- prefix: {name}")
        res = await self.run(["network", "rm", name], check=False)
        return res.returncode == 0 or "not found" in res.stderr.lower()


def lease_from_labels(name: str, labels: dict[str, str]) -> Lease | None:
    try:
        lab = labels[LABEL_LAB]
        lease = Lease(name=name, lab=lab, team_id=int(labels[LABEL_TEAM]),
                      port=int(labels[LABEL_PORT]), expires_at=float(labels[LABEL_EXPIRES]),
                      created_at=float(labels[LABEL_CREATED]),
                      labs_dir=labels.get(LABEL_LABS_DIR, ""))
    except (KeyError, ValueError):
        return None
    if labels.get(LABEL_PROJECT) != lease.project or not PROJECT_RE.match(lease.project):
        return None
    return lease


def _json_list(text: str) -> list[dict]:
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []
