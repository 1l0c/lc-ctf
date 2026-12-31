"""Instance lifecycle: start, extend, restart, stop, list and reconcile.

The spawner keeps no state of its own. Each instance is a Compose project
``ctf-<slug>-t<team_id>`` plus a "lease": a Docker volume whose labels hold the lab, team id,
port and expiry. Everything is rebuilt from Docker on every request, so a restarted spawner
carries on where the previous one stopped, and the reconcile loop removes whatever is expired
or inconsistent. In-memory locks only serialise concurrent requests.
"""

import asyncio
import ipaddress
import json
import logging
import random
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from .config import Settings
from .docker import (Container, DockerCLI, DockerError, Lease, parse_project, project_name,
                     team_network_name)

log = logging.getLogger("spawner")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\Z")
STAGE_RE = re.compile(r"^[a-z0-9_]{1,64}\Z")
FLAG_RE = re.compile(r"^FLAG\{[0-9a-f]{32}\}\Z")
MAX_TEAM_ID = 2_147_483_647
MAX_STAGES = 16
# A lease without containers that is younger than this may belong to a start in progress
# (for example in a previous spawner process that is still shutting down).
LEASE_GRACE_SECONDS = 15.0


class SpawnerError(Exception):
    STATUS = {"bad_request": 400, "unauthorized": 401, "unknown_lab": 404, "not_running": 404,
              "no_free_port": 503, "start_failed": 500, "internal": 500}

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status(self) -> int:
        return self.STATUS.get(self.code, 500)


# --------------------------------------------------------------------------- validation

def validate_team_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_TEAM_ID:
        raise SpawnerError("bad_request", "team_id must be a positive integer")
    return value


def parse_team_id_path(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,10}", value):
        raise SpawnerError("bad_request", "team_id must be a positive integer")
    return validate_team_id(int(value))


def validate_flags(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or not value or len(value) > MAX_STAGES:
        raise SpawnerError("bad_request", f"flags must be an object with 1 to {MAX_STAGES} entries")
    for k, v in value.items():
        if not isinstance(k, str) or not STAGE_RE.match(k):
            raise SpawnerError("bad_request", "flag keys must match [a-z0-9_]{1,64}")
        if not isinstance(v, str) or not FLAG_RE.match(v):
            raise SpawnerError("bad_request", "flag values must look like FLAG{<32 hex digits>}")
    return dict(value)


def validate_seconds(value: object, name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise SpawnerError("bad_request", f"{name} must be an integer from 1 to {maximum}")
    return value


def iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(int(ts), UTC).isoformat().replace("+00:00", "Z")


def app_container(containers: list[Container]) -> Container | None:
    return next((c for c in containers if c.service == "app"), None)


def app_alive(containers: list[Container]) -> bool:
    app = app_container(containers)
    return app is not None and app.status in ("running", "restarting", "created")


def instance_state(containers: list[Container]) -> str:
    app = app_container(containers)
    if app and app.status == "running" and app.health in ("healthy", ""):
        return "running"
    return "starting"


@dataclass
class ProjectState:
    lease: Lease | None          # the lease with the latest expiry
    extra_leases: list[Lease]    # older duplicates (left behind by an extension)
    containers: list[Container]

    @property
    def all_leases(self) -> list[Lease]:
        return ([self.lease] if self.lease else []) + self.extra_leases


def decide_cleanup(state: ProjectState, now: float) -> str | None:
    """Why the project should be torn down, or None if it is healthy (or still starting)."""
    lease, containers = state.lease, state.containers
    if lease is None:
        return "orphan containers without a lease" if containers else None
    if lease.expires_at <= now:
        return "expired"
    if now - lease.created_at < LEASE_GRACE_SECONDS:
        return None
    if not containers:
        return "lease without containers"
    if not app_alive(containers):
        return "app container is not running"
    return None


class Spawner:
    def __init__(self, settings: Settings, docker: DockerCLI, *, clock=time.time,
                 rng: random.Random | None = None):
        self.s = settings
        self.docker = docker
        self.clock = clock
        self.rng = rng or random.SystemRandom()
        self._instance_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._team_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._alloc_lock = asyncio.Lock()   # port allocation + lease creation
        self._net_lock = asyncio.Lock()     # subnet choice + network creation
        self._start_sem = asyncio.Semaphore(max(1, settings.max_parallel_starts))
        self._busy: set[str] = set()  # projects with a request in progress

    # ------------------------------------------------------------------ labs

    def labs(self) -> list[str]:
        out = []
        try:
            entries = list(self.s.labs_dir.iterdir())
        except OSError:
            return []
        for d in entries:
            if SLUG_RE.match(d.name) and d.is_dir() and (d / "compose.yml").is_file():
                out.append(d.name)
        return sorted(out)

    def require_lab(self, lab: object) -> str:
        if not isinstance(lab, str):
            raise SpawnerError("bad_request", "lab must be a string")
        if not SLUG_RE.match(lab) or lab not in self.labs():
            raise SpawnerError("unknown_lab", "unknown lab")
        return lab

    def compose_file(self, lab: str) -> Path | None:
        path = self.s.labs_dir / lab / "compose.yml"
        return path if SLUG_RE.match(lab) and path.is_file() else None

    def compose_env(self, lab: str, team_id: int, port: int, flags: dict[str, str]) -> dict[str, str]:
        """Exactly the variables of the lab container contract (plus PATH etc. from DockerCLI)."""
        return {
            "CTF_FLAGS": json.dumps(flags, separators=(",", ":")),
            "CTF_TEAM_ID": str(team_id),
            "CTF_NETWORK": team_network_name(team_id),
            "CTF_ALIAS": f"p{port}",
            "CTF_PUBLIC_PORT": str(port),
        }

    # ------------------------------------------------------------------ state from Docker

    async def _my_leases(self) -> tuple[list[Lease], list[str]]:
        """Leases owned by this spawner (same labs dir). Ports and networks use all leases."""
        leases, malformed = await self.docker.list_leases()
        return [l for l in leases if l.labs_dir == str(self.s.labs_dir)], malformed

    async def _project_state(self, project: str) -> ProjectState:
        leases, _ = await self._my_leases()
        containers = await self.docker.list_project_containers(str(self.s.labs_dir), project)
        return self._group(project, [l for l in leases if l.project == project], containers)

    @staticmethod
    def _group(project: str, leases: list[Lease], containers: list[Container]) -> ProjectState:
        leases = sorted(leases, key=lambda l: l.expires_at, reverse=True)
        return ProjectState(lease=leases[0] if leases else None, extra_leases=leases[1:],
                            containers=[c for c in containers if c.project == project])

    def _view(self, lease: Lease, containers: list[Container], state: str | None = None) -> dict:
        now = self.clock()
        return {
            "lab": lease.lab,
            "team_id": lease.team_id,
            "state": state or instance_state(containers),
            "port": lease.port,
            "expires_at": iso_utc(lease.expires_at),
            "remaining_seconds": max(0, int(lease.expires_at - now)),
        }

    # ------------------------------------------------------------------ API operations

    async def list_instances(self, team_id: int | None = None) -> list[dict]:
        leases, _ = await self._my_leases()
        containers = await self.docker.list_project_containers(str(self.s.labs_dir))
        now = self.clock()
        out = []
        for project in sorted({l.project for l in leases}):
            st = self._group(project, [l for l in leases if l.project == project], containers)
            lease = st.lease
            if lease is None or lease.expires_at <= now:
                continue
            if team_id is not None and lease.team_id != team_id:
                continue
            out.append(self._view(lease, st.containers))
        return out

    async def start(self, lab: str, team_id: int, flags: dict[str, str], lifetime: int) -> dict:
        project = project_name(lab, team_id)
        async with self._instance_locks[project]:
            self._busy.add(project)
            try:
                st = await self._project_state(project)
                now = self.clock()
                if st.lease and st.lease.expires_at > now and app_alive(st.containers):
                    return self._view(st.lease, st.containers)  # idempotent
                if st.lease or st.extra_leases or st.containers:
                    await self._teardown(lab, team_id, st)
                return await self._launch(lab, team_id, flags, lifetime, preferred_port=None)
            finally:
                self._busy.discard(project)

    async def restart(self, lab: str, team_id: int, flags: dict[str, str], lifetime: int) -> dict:
        project = project_name(lab, team_id)
        async with self._instance_locks[project]:
            self._busy.add(project)
            try:
                st = await self._project_state(project)
                preferred = st.lease.port if st.lease else None
                if st.lease or st.extra_leases or st.containers:
                    await self._teardown(lab, team_id, st)
                return await self._launch(lab, team_id, flags, lifetime, preferred_port=preferred)
            finally:
                self._busy.discard(project)

    async def extend(self, lab: str, team_id: int, seconds: int) -> dict:
        project = project_name(lab, team_id)
        async with self._instance_locks[project]:
            st = await self._project_state(project)
            now = self.clock()
            if not st.lease or st.lease.expires_at <= now or not app_alive(st.containers):
                raise SpawnerError("not_running", "no running instance of this lab for this team")
            expires = min(st.lease.expires_at + seconds, now + self.s.max_lifetime_seconds)
            new = replace(st.lease, name=self._lease_name(lab, team_id), expires_at=expires)
            await self.docker.create_lease(new)
            for old in st.all_leases:
                await self.docker.remove_volume(old.name)
            return self._view(new, st.containers)

    async def stop(self, lab: str, team_id: int) -> None:
        project = project_name(lab, team_id)
        async with self._instance_locks[project]:
            self._busy.add(project)
            try:
                st = await self._project_state(project)
                if st.lease or st.extra_leases or st.containers:
                    await self._teardown(lab, team_id, st)
            finally:
                self._busy.discard(project)
        await self._maybe_remove_team_network(team_id)

    # ------------------------------------------------------------------ internals

    @staticmethod
    def _lease_name(lab: str, team_id: int) -> str:
        return f"ctf-lease-{lab}-t{team_id}-{secrets.token_hex(4)}"

    async def _launch(self, lab: str, team_id: int, flags: dict[str, str], lifetime: int,
                      preferred_port: int | None) -> dict:
        compose_file = self.compose_file(lab)
        if compose_file is None:
            raise SpawnerError("unknown_lab", "unknown lab")
        async with self._team_locks[team_id]:
            await self._ensure_team_network(team_id)
            async with self._alloc_lock:
                port = await self._allocate_port(preferred_port)
                now = self.clock()
                # Provisional expiry that covers the start; replaced once the lab is ready so
                # the team gets its full lifetime from that moment.
                lease = Lease(name=self._lease_name(lab, team_id), lab=lab, team_id=team_id,
                              port=port, expires_at=now + lifetime + self.s.start_timeout,
                              created_at=now, labs_dir=str(self.s.labs_dir))
                await self.docker.create_lease(lease)
        env = self.compose_env(lab, team_id, port, flags)
        t0 = time.monotonic()
        try:
            async with self._start_sem:
                await self.docker.compose_up(lease.project, str(compose_file), env,
                                             self.s.start_timeout)
        except DockerError as exc:
            log.error("start of %s failed: %s", lease.project, exc)
            try:
                await self._teardown(lab, team_id, ProjectState(lease, [], []))
                await self._maybe_remove_team_network(team_id)
            except Exception:  # reconcile will retry
                log.exception("clean-up after failed start of %s failed", lease.project)
            raise SpawnerError("start_failed", _short_error(exc)) from None
        ready = replace(lease, name=self._lease_name(lab, team_id),
                        expires_at=self.clock() + lifetime)
        await self.docker.create_lease(ready)
        await self.docker.remove_volume(lease.name)
        log.info("started %s on port %d in %.1fs", lease.project, port, time.monotonic() - t0)
        containers = await self.docker.list_project_containers(str(self.s.labs_dir), lease.project)
        return self._view(ready, containers)

    async def _teardown(self, lab: str, team_id: int, st: ProjectState) -> None:
        """Remove the project's containers, volumes and networks, then its leases."""
        project = project_name(lab, team_id)
        port = st.lease.port if st.lease else 0
        env = self.compose_env(lab, team_id, port, {})
        compose_file = self.compose_file(lab)
        t0 = time.monotonic()
        try:
            await self.docker.compose_down(project, str(compose_file) if compose_file else None,
                                           env, self.s.stop_timeout)
        except DockerError as exc:
            log.warning("compose down %s failed (%s); retrying without the compose file",
                        project, exc)
            try:
                await self.docker.compose_down(project, None, env, self.s.stop_timeout)
            except DockerError:
                log.warning("compose down %s failed again; removing containers", project)
            left = await self.docker.list_project_containers(str(self.s.labs_dir), project)
            await self.docker.remove_containers([c.id for c in left])
            left = await self.docker.list_project_containers(str(self.s.labs_dir), project)
            if left:
                raise SpawnerError("internal", f"could not remove instance {project}") from None
        for lease in st.all_leases:
            await self.docker.remove_volume(lease.name)
        log.info("removed %s in %.1fs", project, time.monotonic() - t0)

    async def _allocate_port(self, preferred: int | None) -> int:
        leases, _ = await self.docker.list_leases()
        containers = await self.docker.list_project_containers(str(self.s.labs_dir))
        used = {l.port for l in leases}
        for c in containers:
            used |= c.ports
        free = [p for p in range(self.s.port_min, self.s.port_max + 1) if p not in used]
        if not free:
            raise SpawnerError("no_free_port", "all instance ports are in use")
        if preferred in free:
            return preferred
        return self.rng.choice(free)

    async def _ensure_team_network(self, team_id: int) -> None:
        """Create ctf-team-<id> (internal) if needed and attach the gateway. Team lock held."""
        name = team_network_name(team_id)
        gateway = self.s.gateway_container
        if await self.docker.container_networks(gateway) is None:
            raise SpawnerError("start_failed", f"gateway container {gateway} is not running")
        nets = {n.name: n for n in await self.docker.list_networks(managed_only=True)}
        net = nets.get(name)
        if net is None:
            async with self._net_lock:
                subnet = await self._pick_subnet()
                try:
                    await self.docker.create_team_network(name, team_id, subnet)
                except DockerError as exc:
                    if "already exists" not in exc.stderr:
                        raise SpawnerError("start_failed", _short_error(exc)) from None
            attached = []
        else:
            attached = net.containers
        if gateway not in attached:
            try:
                await self.docker.network_connect(name, gateway)
            except DockerError as exc:
                raise SpawnerError("start_failed", _short_error(exc)) from None

    async def _pick_subnet(self) -> str | None:
        if not self.s.team_subnet_pool:
            return None
        pool = ipaddress.ip_network(self.s.team_subnet_pool)
        taken = []
        for n in await self.docker.list_networks(managed_only=False):
            for sub in n.subnets:
                try:
                    taken.append(ipaddress.ip_network(sub))
                except ValueError:
                    pass
        for cand in pool.subnets(new_prefix=24):
            if not any(cand.overlaps(t) for t in taken):
                return str(cand)
        raise SpawnerError("start_failed", "no free subnet left for team networks")

    async def _maybe_remove_team_network(self, team_id: int) -> None:
        name = team_network_name(team_id)
        async with self._team_locks[team_id]:
            leases, _ = await self.docker.list_leases()
            if any(l.team_id == team_id for l in leases):
                return
            nets = {n.name: n for n in await self.docker.list_networks(managed_only=True)}
            net = nets.get(name)
            if net is None:
                return
            others = [c for c in net.containers if c != self.s.gateway_container]
            if others:
                return
            await self.docker.network_disconnect(name, self.s.gateway_container)
            if await self.docker.network_remove(name):
                log.info("removed network %s", name)

    # ------------------------------------------------------------------ reconcile

    async def reconcile(self) -> dict[str, list[str]]:
        """Remove expired instances, orphans and unused team networks; re-attach the gateway."""
        report: dict[str, list[str]] = {"removed": [], "leases": [], "networks": []}
        leases, malformed = await self._my_leases()
        containers = await self.docker.list_project_containers(str(self.s.labs_dir))
        now = self.clock()
        for name in malformed:
            await self.docker.remove_volume(name)
            report["leases"].append(name)
        projects = {l.project for l in leases} | {c.project for c in containers}
        for project in sorted(projects):
            if project in self._busy:
                continue
            st = self._group(project, [l for l in leases if l.project == project], containers)
            if decide_cleanup(st, now) is None and not st.extra_leases:
                continue
            parsed = parse_project(project)
            if parsed is None:
                continue
            lab, team_id = parsed
            lock = self._instance_locks[project]
            if lock.locked():
                continue
            async with lock:
                st = await self._project_state(project)
                reason = decide_cleanup(st, self.clock())
                try:
                    if reason:
                        log.info("reconcile: removing %s (%s)", project, reason)
                        await self._teardown(lab, team_id, st)
                        report["removed"].append(project)
                    else:
                        for old in st.extra_leases:
                            await self.docker.remove_volume(old.name)
                            report["leases"].append(old.name)
                except (DockerError, SpawnerError) as exc:
                    log.warning("reconcile: %s: %s", project, exc)

        # Team networks: remove unused ones, make sure the gateway is on every used one.
        leases, _ = await self.docker.list_leases()
        teams_in_use = {l.team_id for l in leases}
        gateway = self.s.gateway_container
        gw_nets = await self.docker.container_networks(gateway)
        for net in await self.docker.list_networks(managed_only=True):
            m = re.fullmatch(r"ctf-team-([0-9]{1,10})", net.name)
            if not m:
                continue
            team_id = int(m.group(1))
            if team_id not in teams_in_use:
                before = set(net.containers)
                await self._maybe_remove_team_network(team_id)
                if before <= {gateway}:
                    report["networks"].append(net.name)
            elif gw_nets is not None and net.name not in gw_nets:
                log.info("reconcile: re-attaching %s to %s", gateway, net.name)
                try:
                    await self.docker.network_connect(net.name, gateway)
                except DockerError as exc:
                    log.warning("reconcile: %s", exc)
        return report

    async def remove_all(self) -> list[str]:
        """Tear down every instance of this spawner and its team networks (end of an event)."""
        leases, _ = await self._my_leases()
        containers = await self.docker.list_project_containers(str(self.s.labs_dir))
        removed = []
        for project in sorted({l.project for l in leases} | {c.project for c in containers}):
            parsed = parse_project(project)
            if parsed is None:
                continue
            async with self._instance_locks[project]:
                await self._teardown(*parsed, await self._project_state(project))
            removed.append(project)
        for net in await self.docker.list_networks(managed_only=True):
            m = re.fullmatch(r"ctf-team-([0-9]{1,10})", net.name)
            if m:
                await self._maybe_remove_team_network(int(m.group(1)))
        return removed

    async def reconcile_forever(self) -> None:
        while True:
            try:
                rep = await self.reconcile()
                if any(rep.values()):
                    log.info("reconcile: %s", rep)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("reconcile failed")
            await asyncio.sleep(self.s.reconcile_interval)


def _short_error(exc: DockerError) -> str:
    text = (exc.stderr or "").strip().splitlines()
    tail = " | ".join(line.strip() for line in text[-3:] if line.strip())
    return (tail or str(exc))[:400]
