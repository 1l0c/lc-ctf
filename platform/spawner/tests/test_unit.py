"""Unit tests: Docker is replaced by FakeDocker (tests/fakes.py) or a recording CLI stub."""

import asyncio
import json
import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fakes import FakeDocker
from spawner import core
from spawner.api import create_app
from spawner.config import ConfigError, Settings
from spawner.core import Spawner, SpawnerError, decide_cleanup, iso_utc
from spawner.docker import Container, DockerCLI, Lease, Result, lease_from_labels

LABS = Path(__file__).parent / "labs"
TOKEN = "unit-test-token-0123456789"
FLAG = "FLAG{" + "a" * 32 + "}"
H = {"X-Spawner-Token": TOKEN}


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def make(port_min=20000, port_max=20199, pool="10.213.0.0/16"):
    settings = Settings(token=TOKEN, labs_dir=LABS.resolve(), port_min=port_min,
                        port_max=port_max, team_subnet_pool=pool)
    fake = FakeDocker(str(LABS.resolve()))
    clock = Clock()
    sp = Spawner(settings, fake, clock=clock, rng=random.Random(1))
    return settings, fake, clock, sp


@pytest.fixture
def env():
    settings, fake, clock, sp = make()
    client = TestClient(create_app(settings, sp, run_reconcile=False))
    return client, fake, clock, sp


def start_body(**kw):
    body = {"lab": "sample-basic", "team_id": 7, "flags": {"main": FLAG}, "lifetime_seconds": 900}
    body.update(kw)
    return body


# ------------------------------------------------------------------ auth and validation

def test_healthz_needs_no_token(env):
    client, *_ = env
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.parametrize("headers", [{}, {"X-Spawner-Token": "wrong"},
                                     {"X-Spawner-Token": TOKEN + "x"}, {"X-Spawner-Token": ""}])
@pytest.mark.parametrize("method,path", [("get", "/labs"), ("get", "/instances"),
                                         ("post", "/instances"), ("delete", "/instances/sample-basic/1"),
                                         ("get", "/nope")])
def test_token_required(env, headers, method, path):
    client, fake, *_ = env
    r = getattr(client, method)(path, headers=headers)
    assert r.status_code == 401
    assert r.json() == {"error": "unauthorized", "message": "missing or invalid X-Spawner-Token"}
    assert fake.calls == []


def test_token_is_compared_in_constant_time():
    import inspect
    from spawner import api
    assert "hmac.compare_digest" in inspect.getsource(api)


def test_labs_lists_only_folders_with_compose(env):
    client, *_ = env
    r = client.get("/labs", headers=H)
    assert r.json() == {"labs": ["sample-basic", "sample-broken", "sample-private"]}  # not _testbase


@pytest.mark.parametrize("lab", ["nope", "_testbase", "../sample-basic", "SAMPLE-BASIC", "sample-basic/..", ""])
def test_unknown_lab(env, lab):
    client, fake, *_ = env
    r = client.post("/instances", headers=H, json=start_body(lab=lab))
    assert r.status_code == 404 and r.json()["error"] == "unknown_lab"
    assert not any(c[0] == "up" for c in fake.calls)


@pytest.mark.parametrize("patch", [
    {"team_id": "7"}, {"team_id": 7.0}, {"team_id": True}, {"team_id": 0}, {"team_id": -1},
    {"team_id": 2**40}, {"lab": 5}, {"flags": {}}, {"flags": []}, {"flags": {"main": "x"}},
    {"flags": {"Main!": FLAG}}, {"flags": {"main": FLAG + "\n"}}, {"lifetime_seconds": 0},
    {"lifetime_seconds": "900"}, {"lifetime_seconds": 10**9}, {"image": "alpine"},
    {"command": "sh"}, {"port": 20001}, {"env": {"A": "b"}},
])
def test_bad_request(env, patch):
    client, fake, *_ = env
    r = client.post("/instances", headers=H, json=start_body(**patch))
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_request"
    assert fake.calls == []


@pytest.mark.parametrize("payload", [b"not json", b"[1,2]", b"", b"null"])
def test_bad_json(env, payload):
    client, *_ = env
    r = client.post("/instances", headers={**H, "content-type": "application/json"}, content=payload)
    assert r.status_code == 400 and r.json()["error"] == "bad_request"


def test_missing_field(env):
    client, *_ = env
    body = start_body()
    del body["flags"]
    r = client.post("/instances", headers=H, json=body)
    assert r.status_code == 400 and "flags" in r.json()["message"]


@pytest.mark.parametrize("path", ["/instances/sample-basic/abc", "/instances/sample-basic/-1",
                                  "/instances/sample-basic/0", "/instances/sample-basic/1e3"])
def test_bad_team_in_path(env, path):
    client, *_ = env
    r = client.delete(path, headers=H)
    assert r.status_code == 400 and r.json()["error"] == "bad_request"


def test_unknown_route_uses_error_format(env):
    client, *_ = env
    r = client.get("/nope", headers=H)
    assert r.status_code == 404 and set(r.json()) == {"error", "message"}
    r = client.put("/instances", headers=H)
    assert r.status_code == 405 and r.json()["error"] == "bad_request"


# ------------------------------------------------------------------ lifecycle

def test_start_returns_instance_and_passes_contract_env(env):
    client, fake, clock, _ = env
    r = client.post("/instances", headers=H, json=start_body())
    assert r.status_code == 200, r.text
    inst = r.json()
    assert set(inst) == {"lab", "team_id", "state", "port", "expires_at", "remaining_seconds"}
    assert inst["lab"] == "sample-basic" and inst["team_id"] == 7 and inst["state"] == "running"
    assert 20000 <= inst["port"] <= 20199
    assert inst["remaining_seconds"] == 900
    assert inst["expires_at"] == iso_utc(clock.t + 900) and inst["expires_at"].endswith("Z")
    (env_vars,) = fake.up_env
    assert env_vars == {"CTF_FLAGS": json.dumps({"main": FLAG}, separators=(",", ":")),
                        "CTF_TEAM_ID": "7", "CTF_NETWORK": "ctf-team-7",
                        "CTF_ALIAS": f"p{inst['port']}", "CTF_PUBLIC_PORT": str(inst["port"])}
    # network created internal with an explicit subnet that avoids the foreign 10.213.0.0/24
    assert ("net_create", "ctf-team-7", "10.213.1.0/24") in fake.calls
    assert ("net_connect", "ctf-team-7", "ctf-gateway") in fake.calls


def test_double_start_is_idempotent(env):
    client, fake, clock, _ = env
    a = client.post("/instances", headers=H, json=start_body()).json()
    clock.t += 5
    b = client.post("/instances", headers=H, json=start_body(lifetime_seconds=60)).json()
    assert b["port"] == a["port"] and b["expires_at"] == a["expires_at"]
    assert b["remaining_seconds"] == 895
    assert sum(1 for c in fake.calls if c[0] == "up") == 1


def test_concurrent_starts_same_lab_team_start_once():
    settings, fake, clock, sp = make()
    fake.up_delay = 0.05

    async def go():
        return await asyncio.gather(*[sp.start("sample-basic", 7, {"main": FLAG}, 900)
                                      for _ in range(5)])

    results = asyncio.run(go())
    assert len({r["port"] for r in results}) == 1
    assert sum(1 for c in fake.calls if c[0] == "up") == 1
    assert sum(1 for c in fake.calls if c[0] == "net_create") == 1


def test_concurrent_starts_different_teams_get_distinct_ports():
    settings, fake, clock, sp = make()
    fake.up_delay = 0.01

    async def go():
        return await asyncio.gather(*[sp.start(lab, team, {"main": FLAG}, 900)
                                      for team in range(1, 21) for lab in ("sample-basic", "sample-private")])

    results = asyncio.run(go())
    ports = [r["port"] for r in results]
    assert len(ports) == len(set(ports)) == 40
    subnets = [c[2] for c in fake.calls if c[0] == "net_create"]
    assert len(subnets) == len(set(subnets)) == 20


def test_no_free_port():
    settings, fake, clock, sp = make(port_min=20000, port_max=20001)
    client = TestClient(create_app(settings, sp, run_reconcile=False))
    assert client.post("/instances", headers=H, json=start_body(team_id=1)).status_code == 200
    assert client.post("/instances", headers=H, json=start_body(team_id=2)).status_code == 200
    r = client.post("/instances", headers=H, json=start_body(team_id=3))
    assert r.status_code == 503 and r.json()["error"] == "no_free_port"
    # ports held by orphan containers (no lease) are not handed out either
    client.delete("/instances/sample-basic/1", headers=H)
    fake.add_container("ctf-sample-basic-t99", port=20000, team=99)
    fake.add_container("ctf-sample-basic-t98", port=20001, team=98)
    r = client.post("/instances", headers=H, json=start_body(team_id=3))
    assert r.status_code == 503


def test_leases_of_another_labs_dir_are_ignored_but_hold_their_port():
    settings, fake, clock, sp = make(port_min=20000, port_max=20001)
    fake.leases["x"] = Lease("x", "sample-basic", 1, 20000, clock.t - 10, clock.t - 100, "/elsewhere")

    async def go():
        rep = await sp.reconcile()
        inst = await sp.start("sample-basic", 2, {"main": FLAG}, 60)
        return rep, inst, await sp.list_instances()

    rep, inst, listed = asyncio.run(go())
    assert rep["removed"] == [] and "x" in fake.leases  # expired, but not ours
    assert inst["port"] == 20001
    assert [i["team_id"] for i in listed] == [2]


def test_port_allocation_prefers_given_port_and_skips_used():
    settings, fake, clock, sp = make(port_min=20000, port_max=20004)
    fake.leases["l1"] = Lease("l1", "sample-basic", 1, 20002, clock.t + 100, clock.t)
    fake.add_container("ctf-sample-private-t2", port=20003, team=2)

    async def go():
        return [await sp._allocate_port(20004), await sp._allocate_port(20002),
                *[await sp._allocate_port(None) for _ in range(30)]]

    first, second, *rest = asyncio.run(go())
    assert first == 20004
    assert second not in (20002, 20003)
    assert set(rest) <= {20000, 20001, 20004}


def test_start_failed_cleans_up(env):
    client, fake, *_ = env
    fake.fail_up.add("sample-broken")
    r = client.post("/instances", headers=H, json=start_body(lab="sample-broken"))
    assert r.status_code == 500
    assert r.json() == {"error": "start_failed", "message": "container app is unhealthy"}
    assert fake.leases == {} and fake.containers == []
    assert fake.networks == {}  # nothing else of the team runs, so its network goes too


def test_start_fails_without_gateway(env):
    client, fake, *_ = env
    fake.gateway_running = False
    r = client.post("/instances", headers=H, json=start_body())
    assert r.status_code == 500 and r.json()["error"] == "start_failed"
    assert fake.leases == {}


def test_extend_adds_seconds(env):
    client, fake, clock, _ = env
    a = client.post("/instances", headers=H, json=start_body()).json()
    clock.t += 100
    r = client.post("/instances/sample-basic/7/extend", headers=H, json={"seconds": 600})
    assert r.status_code == 200
    b = r.json()
    assert b["remaining_seconds"] == 900 - 100 + 600
    assert b["expires_at"] == iso_utc(clock.t - 100 + 1500)
    assert b["port"] == a["port"]
    assert len(fake.leases) == 1  # old lease replaced


def test_extend_is_capped(env):
    client, fake, clock, _ = env
    client.post("/instances", headers=H, json=start_body())
    r = client.post("/instances/sample-basic/7/extend", headers=H, json={"seconds": 86400})
    assert r.json()["remaining_seconds"] == 86400


@pytest.mark.parametrize("body", [{"seconds": 0}, {"seconds": "60"}, {}, {"seconds": 60, "x": 1}])
def test_extend_bad_request(env, body):
    client, *_ = env
    client.post("/instances", headers=H, json=start_body())
    r = client.post("/instances/sample-basic/7/extend", headers=H, json=body)
    assert r.status_code == 400 and r.json()["error"] == "bad_request"


def test_extend_not_running(env):
    client, fake, clock, _ = env
    r = client.post("/instances/sample-basic/7/extend", headers=H, json={"seconds": 60})
    assert r.status_code == 404 and r.json()["error"] == "not_running"
    client.post("/instances", headers=H, json=start_body(lifetime_seconds=60))
    clock.t += 61  # expired but not reaped yet
    r = client.post("/instances/sample-basic/7/extend", headers=H, json={"seconds": 60})
    assert r.status_code == 404 and r.json()["error"] == "not_running"


def test_restart_recreates_and_keeps_port(env):
    client, fake, clock, _ = env
    a = client.post("/instances", headers=H, json=start_body()).json()
    clock.t += 300
    r = client.post("/instances/sample-basic/7/restart", headers=H,
                    json={"flags": {"main": FLAG}, "lifetime_seconds": 900})
    assert r.status_code == 200
    b = r.json()
    assert b["port"] == a["port"] and b["remaining_seconds"] == 900
    ups = [c for c in fake.calls if c[0] in ("up", "down")]
    assert [c[0] for c in ups] == ["up", "down", "up"]
    assert len(fake.leases) == 1 and len(fake.containers) == 1
    assert "ctf-team-7" in fake.networks  # not removed in between


def test_restart_when_nothing_runs_starts(env):
    client, fake, *_ = env
    r = client.post("/instances/sample-basic/7/restart", headers=H,
                    json={"flags": {"main": FLAG}, "lifetime_seconds": 900})
    assert r.status_code == 200 and r.json()["state"] == "running"


def test_delete_and_noop_delete(env):
    client, fake, *_ = env
    r = client.delete("/instances/sample-basic/7", headers=H)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert not any(c[0] == "down" for c in fake.calls)
    client.post("/instances", headers=H, json=start_body())
    client.post("/instances", headers=H, json=start_body(lab="sample-private"))
    assert client.delete("/instances/sample-basic/7", headers=H).json() == {"ok": True}
    assert "ctf-team-7" in fake.networks  # sample-private still uses it
    assert client.delete("/instances/sample-private/7", headers=H).json() == {"ok": True}
    assert fake.networks == {} and fake.leases == {} and fake.containers == []


def test_delete_falls_back_when_compose_down_fails(env):
    client, fake, *_ = env
    client.post("/instances", headers=H, json=start_body())
    fake.fail_down = True
    assert client.delete("/instances/sample-basic/7", headers=H).status_code == 200
    assert fake.containers == [] and fake.leases == {}


def test_list_instances(env):
    client, fake, clock, _ = env
    client.post("/instances", headers=H, json=start_body(team_id=1))
    client.post("/instances", headers=H, json=start_body(team_id=2, lab="sample-private"))
    all_ = client.get("/instances", headers=H).json()["instances"]
    assert {(i["lab"], i["team_id"]) for i in all_} == {("sample-basic", 1), ("sample-private", 2)}
    one = client.get("/instances?team_id=2", headers=H).json()["instances"]
    assert [(i["lab"], i["team_id"]) for i in one] == [("sample-private", 2)]
    assert client.get("/instances?team_id=x", headers=H).status_code == 400
    assert client.get("/instances?image=x", headers=H).status_code == 400


def test_state_starting_when_not_healthy(env):
    client, fake, *_ = env
    client.post("/instances", headers=H, json=start_body())
    c = fake.containers[0]
    fake.containers[0] = Container(c.id, c.name, c.project, c.service, "running", "starting",
                                   c.config_files, c.networks)
    (inst,) = client.get("/instances", headers=H).json()["instances"]
    assert inst["state"] == "starting"


# ------------------------------------------------------------------ expiry and reconcile

def test_expiry_maths():
    lease = Lease("l", "sample-basic", 1, 20000, expires_at=1000.0, created_at=100.0)
    alive = [Container("i", "n", "ctf-sample-basic-t1", "app", "running", "healthy", "", {})]
    st = core.ProjectState(lease, [], alive)
    assert decide_cleanup(st, 999.9) is None
    assert decide_cleanup(st, 1000.0) == "expired"
    assert decide_cleanup(core.ProjectState(None, [], alive), 0) == "orphan containers without a lease"
    assert decide_cleanup(core.ProjectState(lease, [], []), 110) is None  # within grace
    assert decide_cleanup(core.ProjectState(lease, [], []), 200) == "lease without containers"
    dead = [Container("i", "n", "ctf-sample-basic-t1", "app", "exited", "", "", {})]
    assert decide_cleanup(core.ProjectState(lease, [], dead), 200) == "app container is not running"
    assert iso_utc(0) == "1970-01-01T00:00:00Z"


def test_remaining_seconds_never_negative(env):
    client, fake, clock, sp = env
    client.post("/instances", headers=H, json=start_body(lifetime_seconds=10))
    lease = next(iter(fake.leases.values()))
    assert sp._view(lease, [])["remaining_seconds"] == 10
    clock.t += 50
    assert sp._view(lease, [])["remaining_seconds"] == 0
    assert client.get("/instances", headers=H).json()["instances"] == []  # expired hidden


def test_reconcile_reaps_expired_and_orphans_and_frees_ports():
    settings, fake, clock, sp = make()

    async def go():
        a = await sp.start("sample-basic", 1, {"main": FLAG}, 60)
        b = await sp.start("sample-basic", 2, {"main": FLAG}, 3600)
        # orphan: containers without a lease (spawner lost it), on team 3's network
        fake.networks["ctf-team-3"] = fake.networks["ctf-team-2"].__class__(
            "ctf-team-3", "ctf-team-3", {}, [], ["ctf-gateway"])
        fake.add_container("ctf-sample-private-t3", port=20150, team=3)
        # stale lease without containers (crash during a start)
        fake.leases["ctf-lease-sample-private-t4-x"] = Lease(
            "ctf-lease-sample-private-t4-x", "sample-private", 4, 20160, clock.t + 999, clock.t - 100,
            str(LABS.resolve()))
        # duplicate older lease left by an interrupted extension
        fake.leases["ctf-lease-sample-basic-t2-old"] = Lease(
            "ctf-lease-sample-basic-t2-old", "sample-basic", 2, b["port"], clock.t + 10, clock.t - 5,
            str(LABS.resolve()))
        clock.t += 61
        rep = await sp.reconcile()
        return a, b, rep

    a, b, rep = asyncio.run(go())
    assert set(rep["removed"]) == {"ctf-sample-basic-t1", "ctf-sample-private-t3", "ctf-sample-private-t4"}
    assert rep["leases"] == ["ctf-lease-sample-basic-t2-old"]
    assert {l.project for l in fake.leases.values()} == {"ctf-sample-basic-t2"}
    assert {c.project for c in fake.containers} == {"ctf-sample-basic-t2"}
    assert set(fake.networks) == {"ctf-team-2"}  # teams 1 and 3 networks removed


def test_reconcile_reattaches_gateway():
    settings, fake, clock, sp = make()

    async def go():
        await sp.start("sample-basic", 1, {"main": FLAG}, 600)
        await fake.network_disconnect("ctf-team-1", "ctf-gateway")  # gateway was recreated
        await sp.reconcile()

    asyncio.run(go())
    assert "ctf-gateway" in fake.networks["ctf-team-1"].containers


def test_reconcile_skips_busy_projects():
    settings, fake, clock, sp = make()
    fake.up_delay = 0.2

    async def go():
        task = asyncio.create_task(sp.start("sample-basic", 1, {"main": FLAG}, 600))
        await asyncio.sleep(0.05)  # lease exists, containers not yet
        clock.t += 100  # past the grace period
        rep = await sp.reconcile()
        return rep, await task

    rep, inst = asyncio.run(go())
    assert rep["removed"] == [] and inst["state"] == "running"


# ------------------------------------------------------------------ docker CLI layer

class RecordingCLI(DockerCLI):
    def __init__(self, outputs=None):
        super().__init__("docker")
        self.seen = []
        self.outputs = outputs or {}

    async def run(self, args, *, env=None, timeout=None, check=True):
        self.seen.append((list(args), env))
        return Result(0, self.outputs.get(args[0], ""), "")


def test_compose_commands_are_argument_lists(monkeypatch):
    monkeypatch.setenv("CTF_SPAWNER_TOKEN", "secret-token-should-not-leak")
    cli = RecordingCLI()
    env = {"CTF_FLAGS": "{}", "CTF_TEAM_ID": "1", "CTF_NETWORK": "ctf-team-1",
           "CTF_ALIAS": "p20001", "CTF_PUBLIC_PORT": "20001"}
    asyncio.run(cli.compose_up("ctf-sample-basic-t1", "/labs/sample-basic/compose.yml", env, 60))
    asyncio.run(cli.compose_down("ctf-sample-basic-t1", "/labs/sample-basic/compose.yml", env, 60))
    (up, up_env), (down, _) = cli.seen
    assert up == ["compose", "-p", "ctf-sample-basic-t1", "-f", "/labs/sample-basic/compose.yml",
                  "up", "-d", "--no-build", "--pull", "never", "--wait"]
    assert down == ["compose", "-p", "ctf-sample-basic-t1", "-f", "/labs/sample-basic/compose.yml",
                    "down", "-v", "--remove-orphans", "--timeout", "3"]
    assert up_env == env
    with pytest.raises(ValueError):
        asyncio.run(cli.compose_down("other-project", None, env, 60))


def test_cli_env_never_contains_spawner_token(monkeypatch):
    monkeypatch.setenv("CTF_SPAWNER_TOKEN", "secret-token-should-not-leak")
    monkeypatch.setenv("PATH", "/usr/bin")
    cli = DockerCLI("echo")

    res = asyncio.run(cli.run(["x"]))
    assert res.stdout.strip() == "x"
    assert "CTF_SPAWNER_TOKEN" not in cli.base_env
    printenv = DockerCLI("/usr/bin/env")
    out = asyncio.run(printenv.run([], env={"CTF_TEAM_ID": "1"})).stdout
    assert "CTF_SPAWNER_TOKEN" not in out and "CTF_TEAM_ID=1" in out


def test_cli_timeout_kills_process():
    cli = DockerCLI("sleep")
    from spawner.docker import DockerError
    with pytest.raises(DockerError) as ei:
        asyncio.run(cli.run(["5"], timeout=0.2))
    assert ei.value.returncode is None


def test_container_listing_filters_foreign_projects():
    inspect = [
        {"Id": "a", "Name": "/ctf-sample-basic-t1-app-1", "State": {"Status": "running",
         "Health": {"Status": "healthy"}}, "Config": {"Labels": {
             "com.docker.compose.project": "ctf-sample-basic-t1", "com.docker.compose.service": "app",
             "com.docker.compose.project.config_files": "/srv/labs/sample-basic/compose.yml"}},
         "NetworkSettings": {"Networks": {"ctf-team-1": {"Aliases": ["p20001", "app"]}}}},
        {"Id": "b", "Name": "/x", "State": {}, "Config": {"Labels": {   # not ctf-<slug>-t<id>
             "com.docker.compose.project": "core",
             "com.docker.compose.project.config_files": "/srv/labs/x/compose.yml"}}},
        {"Id": "c", "Name": "/y", "State": {}, "Config": {"Labels": {   # other labs dir
             "com.docker.compose.project": "ctf-price-tag-t1",
             "com.docker.compose.project.config_files": "/home/x/labs/price-tag/compose.yml"}}},
    ]
    cli = RecordingCLI({"ps": "a\nb\nc\n", "inspect": json.dumps(inspect)})
    (c,) = asyncio.run(cli.list_project_containers("/srv/labs"))
    assert c.project == "ctf-sample-basic-t1" and c.ports == {20001} and c.health == "healthy"


def test_lease_labels_roundtrip():
    labels = {"ctf.lab": "sample-basic", "ctf.team": "3", "ctf.port": "20005",
              "ctf.expires-at": "1800000900.000", "ctf.created-at": "1800000000.000",
              "ctf.project": "ctf-sample-basic-t3"}
    lease = lease_from_labels("ctf-lease-x", labels)
    assert lease and lease.port == 20005 and lease.team_id == 3 and lease.expires_at == 1800000900
    assert lease_from_labels("v", {**labels, "ctf.project": "ctf-other-t3"}) is None
    assert lease_from_labels("v", {**labels, "ctf.port": "x"}) is None


def test_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CTF_LABS_DIR", str(tmp_path))
    monkeypatch.setenv("CTF_SPAWNER_TOKEN", "short")
    with pytest.raises(ConfigError):
        Settings.from_env()
    monkeypatch.setenv("CTF_SPAWNER_TOKEN", "x" * 32)
    s = Settings.from_env()
    assert s.port_min == 20000 and s.port_max == 20199 and s.gateway_container == "ctf-gateway"
    monkeypatch.setenv("CTF_TEAM_SUBNET_POOL", "10.0.0.0/25")
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_remove_all():
    settings, fake, clock, sp = make()

    async def go():
        for team in (1, 2):
            await sp.start("sample-basic", team, {"main": FLAG}, 600)
        await sp.start("sample-private", 2, {"main": FLAG}, 600)
        fake.add_container("ctf-sample-basic-t3", port=20190, team=3)  # orphan
        return await sp.remove_all()

    removed = asyncio.run(go())
    assert removed == ["ctf-sample-basic-t1", "ctf-sample-basic-t2", "ctf-sample-basic-t3", "ctf-sample-private-t2"]
    assert fake.leases == {} and fake.containers == [] and fake.networks == {}
