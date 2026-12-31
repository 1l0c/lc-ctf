"""In-memory stand-in for DockerCLI used by the unit tests."""

import asyncio
from dataclasses import replace

from spawner.docker import Container, DockerError, Lease, Network, parse_project


class FakeDocker:
    def __init__(self, labs_dir: str, gateway: str = "ctf-gateway"):
        self.labs_dir = labs_dir.rstrip("/")
        self.gateway = gateway
        self.gateway_running = True
        self.leases: dict[str, Lease] = {}
        self.containers: list[Container] = []
        self.networks: dict[str, Network] = {}
        self.foreign_subnets = ["10.213.0.0/24"]  # a network we must not collide with
        self.calls: list[tuple] = []
        self.up_delay = 0.0
        self.fail_up: set[str] = set()     # labs whose compose up fails
        self.fail_down = False
        self.up_env: list[dict] = []
        self._n = 0

    # leases
    async def list_leases(self):
        await asyncio.sleep(0)
        return list(self.leases.values()), []

    async def create_lease(self, lease: Lease):
        self.calls.append(("create_lease", lease.name))
        self.leases[lease.name] = lease

    async def remove_volume(self, name: str):
        self.calls.append(("remove_volume", name))
        self.leases.pop(name, None)

    # containers
    async def list_project_containers(self, labs_dir, project=None):
        assert labs_dir.rstrip("/") == self.labs_dir
        return [c for c in self.containers if project is None or c.project == project]

    async def container_networks(self, name):
        if name == self.gateway and self.gateway_running:
            return [n.name for n in self.networks.values() if self.gateway in n.containers] + ["platform"]
        return None

    def add_container(self, project: str, service: str = "app", status: str = "running",
                      health: str = "healthy", port: int | None = None, team: int | None = None):
        self._n += 1
        nets = {}
        if port is not None:
            nets[f"ctf-team-{team}"] = [f"p{port}"]
        c = Container(id=f"id{self._n}", name=f"{project}-{service}-1", project=project,
                      service=service, status=status, health=health,
                      config_files=f"{self.labs_dir}/x/compose.yml", networks=nets)
        self.containers.append(c)
        return c

    async def compose_up(self, project, compose_file, env, timeout):
        self.calls.append(("up", project))
        self.up_env.append(dict(env))
        if self.up_delay:
            await asyncio.sleep(self.up_delay)
        lab, team = parse_project(project)
        assert env["CTF_NETWORK"] in self.networks, "network must exist before up"
        assert self.gateway in self.networks[env["CTF_NETWORK"]].containers
        port = int(env["CTF_PUBLIC_PORT"])
        if lab in self.fail_up:
            self.add_container(project, status="running", health="unhealthy", port=port, team=team)
            raise DockerError(["compose", "up"], 1, "container app is unhealthy")
        self.add_container(project, port=port, team=team)
        self._attach(env["CTF_NETWORK"], f"{project}-app-1")

    async def compose_down(self, project, compose_file, env, timeout):
        self.calls.append(("down", project, compose_file))
        if self.fail_down:
            raise DockerError(["compose", "down"], 1, "boom")
        self.containers = [c for c in self.containers if c.project != project]
        for name, n in self.networks.items():
            self.networks[name] = replace(n, containers=[x for x in n.containers
                                                         if not x.startswith(project + "-")])

    async def remove_containers(self, ids):
        self.containers = [c for c in self.containers if c.id not in ids]

    # networks
    async def list_networks(self, managed_only):
        await asyncio.sleep(0)  # let other tasks interleave, like the real CLI
        nets = list(self.networks.values())
        if not managed_only:
            nets.append(Network("f", "foreign", {}, self.foreign_subnets, []))
        return nets

    async def create_team_network(self, name, team_id, subnet):
        self.calls.append(("net_create", name, subnet))
        await asyncio.sleep(0)
        if any(subnet in n.subnets for n in self.networks.values()):
            raise DockerError(["network", "create"], 1, "Pool overlaps with other one")
        self.networks[name] = Network(name, name, {"ctf.managed-by": "ctf-spawner"},
                                      [subnet] if subnet else [], [])

    def _attach(self, net, container):
        n = self.networks[net]
        if container not in n.containers:
            self.networks[net] = replace(n, containers=[*n.containers, container])

    async def network_connect(self, network, container):
        self.calls.append(("net_connect", network, container))
        self._attach(network, container)

    async def network_disconnect(self, network, container):
        n = self.networks.get(network)
        if n:
            self.networks[network] = replace(n, containers=[x for x in n.containers if x != container])

    async def network_remove(self, name):
        self.calls.append(("net_rm", name))
        n = self.networks.get(name)
        if n and n.containers:
            return False
        self.networks.pop(name, None)
        return True
