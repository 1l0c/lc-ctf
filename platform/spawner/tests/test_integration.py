"""Integration tests against the local Docker daemon (``pytest -m integration``).

They build nothing except what is missing, start a throwaway gateway container
(``ctf-test-gateway``, publishing 127.0.0.1:20000-20199) and the spawner as a local process,
and drive real instances of the test labs in tests/labs. Everything they create starts with
``ctf-`` and is removed at the end.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

HERE = Path(__file__).parent
ROOT = HERE.parent
LABS = (HERE / "labs").resolve()
GATEWAY_DIR = (ROOT.parent / "gateway").resolve()
TOKEN = "integration-test-token-0123456789"
GATEWAY = "ctf-test-gateway"
PUBLIC_NET = "ctf-test-public"
PUBLIC_SUBNET = "10.214.0.0/24"
TEAM_BASE = 990000
FLAG_A = "FLAG{" + "a" * 32 + "}"
FLAG_B = "FLAG{" + "b" * 32 + "}"

# The test gateway publishes (and the spawner hands out) only part of the port range, so the
# top ports stay free for lab containers started by hand.
PORT_MAX = int(os.environ.get("CTF_TEST_PORT_MAX", "20179"))

TIMINGS: dict[str, list[float]] = {}


def sh(*args, check=True, timeout=120) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, check=check, timeout=timeout)


def free_local_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ------------------------------------------------------------------ fixtures

def _cleanup():
    for proj in sh("docker", "ps", "-a", "--format", '{{.Label "com.docker.compose.project"}}',
                   "--filter", "label=com.docker.compose.project").stdout.split():
        if proj.startswith("ctf-sample-"):
            sh("docker", "compose", "-p", proj, "down", "-v", "--remove-orphans", "-t", "1",
               check=False)
    for name in sh("docker", "ps", "-a", "--format", "{{.Names}}").stdout.split():
        if name.startswith(("ctf-test-", "ctf-sample-")):
            sh("docker", "rm", "-f", "-v", name, check=False)
    for vol in sh("docker", "volume", "ls", "-q").stdout.split():
        if vol.startswith("ctf-lease-sample-") or vol.startswith("ctf-sample-"):
            sh("docker", "volume", "rm", "-f", vol, check=False)
    for net in sh("docker", "network", "ls", "--format", "{{.Name}}").stdout.split():
        if net.startswith(f"ctf-team-{str(TEAM_BASE)[:3]}") or net.startswith("ctf-sample-") \
                or net == PUBLIC_NET:
            sh("docker", "network", "rm", net, check=False)


@pytest.fixture(scope="session")
def docker_env():
    if sh("docker", "info", check=False).returncode != 0:
        pytest.skip("no Docker daemon")
    if sh("docker", "ps", "-a", "-q", "--filter", "name=^ctf-gateway$").stdout.strip():
        pass  # a real gateway may exist; the tests use their own name and never touch it
    _cleanup()
    # images: test labs (built the way the contract prescribes) and the gateway
    for lab in ("sample-basic", "sample-private"):
        env = {**os.environ, "CTF_FLAGS": "{}", "CTF_TEAM_ID": "0", "CTF_NETWORK": "x",
               "CTF_ALIAS": "x", "CTF_PUBLIC_PORT": "0"}
        subprocess.run(["docker", "compose", "-p", f"ctf-build-{lab}", "-f",
                        str(LABS / lab / "compose.yml"), "build", "-q"], env=env, check=True)
    sh("docker", "build", "-q", "-t", "ctf-gateway:latest", str(GATEWAY_DIR), timeout=600)
    sh("docker", "network", "create", "--subnet", PUBLIC_SUBNET, PUBLIC_NET)
    sh("docker", "run", "-d", "--name", GATEWAY, "--network", PUBLIC_NET, "--read-only",
       "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
       "-p", f"127.0.0.1:20000-{PORT_MAX}:20000-{PORT_MAX}", "ctf-gateway:latest")
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:20000/", timeout=2)
        except urllib.error.HTTPError as e:
            if e.code == 502:
                break
        except OSError:
            time.sleep(0.2)
    yield
    _cleanup()


class SpawnerProc:
    def __init__(self, reconcile_interval=2):
        self.port = free_local_port()
        self.reconcile_interval = reconcile_interval
        self.proc = None

    def start(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("CTF_")}
        env.update(CTF_SPAWNER_TOKEN=TOKEN, CTF_LABS_DIR=str(LABS), CTF_GATEWAY_CONTAINER=GATEWAY,
                   CTF_SPAWNER_LISTEN=f"127.0.0.1:{self.port}",
                   CTF_RECONCILE_INTERVAL=str(self.reconcile_interval), CTF_START_TIMEOUT="60",
                   CTF_PORT_MAX=str(PORT_MAX))
        self.log = open(HERE / ".spawner-test.log", "a")
        self.proc = subprocess.Popen([sys.executable, "-m", "spawner"], cwd=ROOT, env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                if self.call("GET", "/healthz", auth=False)[0] == 200:
                    return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("spawner did not start")

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGKILL)
            self.proc.wait()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(10)

    def call(self, method, path, body=None, auth=True, timeout=120):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                     method=method)
        req.add_header("Content-Type", "application/json")
        if auth:
            req.add_header("X-Spawner-Token", TOKEN)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())


@pytest.fixture(scope="module")
def spawner(docker_env):
    sp = SpawnerProc().start()
    yield sp
    sp.stop()


@pytest.fixture
def sole_spawner(spawner):
    """Pause the shared spawner while a test runs its own: two spawners on one daemon race
    (one's reconcile loop removes a team network the other has just created but not yet
    leased). Production runs exactly one spawner."""
    spawner.stop()
    yield
    spawner.start()


def fetch(port: int, path="/", timeout=5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def start(sp, lab, team, lifetime=900, flag=FLAG_A):
    t0 = time.monotonic()
    code, inst = sp.call("POST", "/instances", {"lab": lab, "team_id": team,
                                                "flags": {"main": flag},
                                                "lifetime_seconds": lifetime})
    TIMINGS.setdefault("start", []).append(time.monotonic() - t0)
    assert code == 200, inst
    return inst


def stop(sp, lab, team):
    t0 = time.monotonic()
    code, body = sp.call("DELETE", f"/instances/{lab}/{team}")
    TIMINGS.setdefault("stop", []).append(time.monotonic() - t0)
    assert (code, body) == (200, {"ok": True})


def project_containers(project, service=None):
    args = ["docker", "ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={project}"]
    if service:
        args += ["--filter", f"label=com.docker.compose.service={service}"]
    return sh(*args).stdout.split()


def leases(project=None):
    out = sh("docker", "volume", "ls", "-q", "--filter", "label=ctf.kind=lease").stdout.split()
    return [v for v in out if project is None or v.startswith(f"ctf-lease-{project[4:]}-")]


def network_exists(name):
    return sh("docker", "network", "inspect", name, check=False).returncode == 0


def wait_for(pred, timeout=20, step=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


PROBE = r"""
import socket, sys
host, port = sys.argv[1], int(sys.argv[2])
try:
    s = socket.create_connection((host, port), timeout=3)
except Exception as e:
    print("ERR", type(e).__name__, e); sys.exit(0)
if len(sys.argv) > 3:
    s.sendall(b"GET / HTTP/1.0\r\nHost: x\r\n\r\n"); print("HTTP", s.recv(200).split(b"\r\n")[0].decode())
else:
    print("OK")
"""


def probe(container, host, port, http=False):
    args = ["docker", "exec", container, "python", "-c", PROBE, host, str(port)]
    if http:
        args.append("http")
    return sh(*args, timeout=30).stdout.strip()


def container_ip(container, network):
    data = json.loads(sh("docker", "inspect", container).stdout)[0]
    return data["NetworkSettings"]["Networks"][network]["IPAddress"]


# ------------------------------------------------------------------ tests

def test_labs_and_auth(spawner):
    assert spawner.call("GET", "/labs") == (200, {"labs": ["sample-basic", "sample-broken", "sample-private"]})
    assert spawner.call("GET", "/labs", auth=False)[0] == 401


def test_lifecycle_through_gateway(spawner):
    team = TEAM_BASE + 1
    project = f"ctf-sample-basic-t{team}"
    inst = start(spawner, "sample-basic", team)
    port = inst["port"]
    assert inst["state"] == "running" and inst["remaining_seconds"] >= 899
    code, body = fetch(port)
    assert code == 200
    assert f"flag={FLAG_A}" in body and f"team={team}" in body
    assert f"host=127.0.0.1:{port}" in body           # Host header preserved
    assert "env_has_flags=False" in body               # CTF_FLAGS dropped before the server
    assert network_exists(f"ctf-team-{team}")
    assert len(leases(project)) == 1

    # idempotent start
    again = start(spawner, "sample-basic", team, lifetime=60)
    assert again["port"] == port and again["expires_at"] == inst["expires_at"]
    assert len(project_containers(project)) == 1

    # extend
    code, ext = spawner.call("POST", f"/instances/sample-basic/{team}/extend", {"seconds": 600})
    assert code == 200 and ext["remaining_seconds"] >= inst["remaining_seconds"] + 590
    assert len(leases(project)) == 1
    code, listed = spawner.call("GET", f"/instances?team_id={team}")
    assert [i["expires_at"] for i in listed["instances"]] == [ext["expires_at"]]

    # restart: fresh containers, same flag, timer reset
    (old_id,) = project_containers(project)
    t0 = time.monotonic()
    code, rst = spawner.call("POST", f"/instances/sample-basic/{team}/restart",
                             {"flags": {"main": FLAG_A}, "lifetime_seconds": 900})
    TIMINGS.setdefault("restart", []).append(time.monotonic() - t0)
    assert code == 200 and rst["remaining_seconds"] >= 899
    (new_id,) = project_containers(project)
    assert new_id != old_id
    assert wait_for(lambda: fetch(rst["port"])[0] == 200, 5)
    assert f"flag={FLAG_A}" in fetch(rst["port"])[1]

    # stop
    stop(spawner, "sample-basic", team)
    assert project_containers(project) == [] and leases(project) == []
    assert not network_exists(f"ctf-team-{team}")
    code, body = fetch(rst["port"])
    assert code == 502 and "no lab instance is running on this port" in body
    stop(spawner, "sample-basic", team)  # no-op
    code, err = spawner.call("POST", f"/instances/sample-basic/{team}/extend", {"seconds": 60})
    assert code == 404 and err["error"] == "not_running"


def test_unused_port_returns_502_quickly(spawner):
    t0 = time.monotonic()
    code, body = fetch(PORT_MAX)
    elapsed = time.monotonic() - t0
    TIMINGS.setdefault("502", []).append(elapsed)
    assert code == 502 and "no lab instance" in body


def test_expiry_is_reaped(spawner):
    team = TEAM_BASE + 2
    project = f"ctf-sample-basic-t{team}"
    inst = start(spawner, "sample-basic", team, lifetime=3)
    assert fetch(inst["port"])[0] == 200
    t0 = time.monotonic()
    assert wait_for(lambda: not project_containers(project), timeout=20)
    TIMINGS.setdefault("expiry_reaped_after_expiry", []).append(time.monotonic() - t0)
    assert leases(project) == []
    assert spawner.call("GET", f"/instances?team_id={team}") == (200, {"instances": []})
    assert wait_for(lambda: not network_exists(f"ctf-team-{team}"), timeout=10)
    assert fetch(inst["port"])[0] == 502


def test_start_failed(spawner):
    team = TEAM_BASE + 3
    code, err = spawner.call("POST", "/instances", {"lab": "sample-broken", "team_id": team,
                                                    "flags": {"main": FLAG_A},
                                                    "lifetime_seconds": 60})
    assert code == 500 and err["error"] == "start_failed", err
    assert project_containers(f"ctf-sample-broken-t{team}") == []
    assert leases(f"ctf-sample-broken-t{team}") == []
    assert wait_for(lambda: not network_exists(f"ctf-team-{team}"), timeout=10)


def test_concurrent_starts(spawner):
    from concurrent.futures import ThreadPoolExecutor
    team_x, team_y = TEAM_BASE + 4, TEAM_BASE + 5
    jobs = [("sample-basic", team_x)] * 4 + [("sample-basic", team_y), ("sample-private", team_y)]
    with ThreadPoolExecutor(len(jobs)) as pool:
        results = list(pool.map(lambda j: start(spawner, j[0], j[1]), jobs))
    assert len({r["port"] for r in results[:4]}) == 1
    assert len({results[0]["port"], results[4]["port"], results[5]["port"]}) == 3
    assert len(project_containers(f"ctf-sample-basic-t{team_x}")) == 1
    for r in (results[0], results[4], results[5]):
        assert fetch(r["port"])[0] == 200
    for lab, team in {("sample-basic", team_x), ("sample-basic", team_y), ("sample-private", team_y)}:
        stop(spawner, lab, team)


def test_isolation(spawner):
    team_a, team_b = TEAM_BASE + 6, TEAM_BASE + 7
    a = start(spawner, "sample-basic", team_a, flag=FLAG_A)
    b = start(spawner, "sample-private", team_b, flag=FLAG_B)
    (app_a,) = project_containers(f"ctf-sample-basic-t{team_a}", "app")
    (app_b,) = project_containers(f"ctf-sample-private-t{team_b}", "app")
    (secret_b,) = project_containers(f"ctf-sample-private-t{team_b}", "secret")
    net_a, net_b = f"ctf-team-{team_a}", f"ctf-team-{team_b}"
    ip_b = container_ip(app_b, net_b)
    gw_on_a = container_ip(GATEWAY, net_a)
    results = {}

    # sanity: team B's app reaches its own private service; the gateway reaches both apps
    results["B app -> own internal.corp:8000"] = probe(app_b, "internal.corp", 8000)
    assert results["B app -> own internal.corp:8000"] == "OK"
    assert fetch(a["port"])[0] == 200 and fetch(b["port"])[0] == 200

    # team A cannot reach team B
    results["A app -> B app IP"] = probe(app_a, ip_b, 8000)
    results["A app -> B alias p<port>"] = probe(app_a, f"p{b['port']}", 8000)
    results["A app -> B internal.corp"] = probe(app_a, "internal.corp", 8000)
    results["A app -> gateway (B's port)"] = probe(app_a, gw_on_a, b["port"], http=True)
    for k in ("A app -> B app IP", "A app -> B alias p<port>", "A app -> B internal.corp"):
        assert results[k].startswith("ERR"), (k, results[k])
    assert results["A app -> gateway (B's port)"].startswith("HTTP HTTP/1.1 403"), results

    # no internet, no LAN, no host services: every IPv4 address of the host (any interface),
    # the default router, public addresses and DNS
    host_ips = [line.split()[3].split("/")[0] for line in
                sh("ip", "-4", "-o", "addr", "show").stdout.splitlines()
                if not line.split()[3].startswith("127.")]
    lan_gw = sh("sh", "-c", "ip -4 route show default | awk '{print $3; exit}'").stdout.strip()
    targets = [("1.1.1.1", 443), ("8.8.8.8", 53), ("example.com", 80), (lan_gw, 80)]
    targets += [(ip, 22) for ip in host_ips]  # SSH: the port most likely to be open on the host
    # the team networks have no address on the host side (inhibit_ipv4)
    for net in (net_a, net_b):
        subnet = json.loads(sh("docker", "network", "inspect", net).stdout)[0]["IPAM"]["Config"][0]["Subnet"]
        prefix = subnet.rsplit(".", 1)[0] + "."
        assert not [ip for ip in host_ips if ip.startswith(prefix)], (net, subnet, host_ips)
        results[f"host has no address in {net} {subnet}"] = "OK"
    for container, label in ((app_a, "A app"), (app_b, "B app"), (secret_b, "B secret")):
        for host, port in targets:
            if not host:
                continue
            key = f"{label} -> {host}:{port}"
            results[key] = probe(container, host, port)
            assert results[key].startswith("ERR"), (key, results[key])
    print("\nISOLATION RESULTS")
    for k, v in results.items():
        print(f"  {k}: {v}")
    stop(spawner, "sample-basic", team_a)
    stop(spawner, "sample-private", team_b)
    assert not network_exists(net_a) and not network_exists(net_b)
    # the lab's private network went with the instance
    assert not [n for n in sh("docker", "network", "ls", "--format", "{{.Name}}").stdout.split()
                if n.startswith(f"ctf-sample-private-t{team_b}")]


def test_state_survives_restart_and_orphans_are_removed(docker_env, sole_spawner):
    sp = SpawnerProc(reconcile_interval=2).start()
    keep, orphan, stale, expire = TEAM_BASE + 8, TEAM_BASE + 9, TEAM_BASE + 10, TEAM_BASE + 11
    try:
        k = start(sp, "sample-basic", keep)
        start(sp, "sample-private", orphan)
        e = start(sp, "sample-basic", expire, lifetime=4)
    finally:
        sp.kill()  # crash: no clean shutdown

    # simulate lost or inconsistent state while the spawner is down
    for vol in leases(f"ctf-sample-private-t{orphan}"):
        sh("docker", "volume", "rm", vol)                       # containers without a lease
    now = time.time()
    sh("docker", "network", "create", "--internal", "--subnet", "10.213.250.0/24",
       "--opt", "com.docker.network.bridge.inhibit_ipv4=true",
       "--label", "ctf.managed-by=ctf-spawner", "--label", "ctf.kind=team-network",
       f"ctf-team-{stale}")
    sh("docker", "volume", "create", "--label", "ctf.managed-by=ctf-spawner",
       "--label", "ctf.kind=lease", "--label", "ctf.lab=sample-basic", "--label", f"ctf.team={stale}",
       "--label", "ctf.port=20170", "--label", f"ctf.expires-at={now + 900}",
       "--label", f"ctf.created-at={now - 60}", "--label", f"ctf.project=ctf-sample-basic-t{stale}",
       "--label", f"ctf.labs-dir={LABS}",
       f"ctf-lease-sample-basic-t{stale}-dead")                     # lease without containers
    time.sleep(5)                                               # `expire` runs out meanwhile

    sp2 = SpawnerProc(reconcile_interval=2).start()
    try:
        assert wait_for(lambda: not project_containers(f"ctf-sample-private-t{orphan}"), 15)
        assert wait_for(lambda: not project_containers(f"ctf-sample-basic-t{expire}"), 15)
        assert wait_for(lambda: not leases(f"ctf-sample-basic-t{stale}"), 15)
        assert wait_for(lambda: not any(network_exists(f"ctf-team-{t}")
                                        for t in (orphan, stale, expire)), 15)
        assert fetch(e["port"])[0] == 502
        # the healthy instance is still known, with the same port and expiry
        code, listed = sp2.call("GET", f"/instances?team_id={keep}")
        assert code == 200 and len(listed["instances"]) == 1
        (inst,) = listed["instances"]
        assert (inst["port"], inst["expires_at"], inst["state"]) == \
            (k["port"], k["expires_at"], "running")
        assert fetch(k["port"])[0] == 200
        # a double start after the restart returns the same instance
        assert start(sp2, "sample-basic", keep)["port"] == k["port"]
        stop(sp2, "sample-basic", keep)
    finally:
        sp2.stop()


def test_gateway_recreated_is_reattached(spawner):
    team = TEAM_BASE + 12
    inst = start(spawner, "sample-basic", team)
    sh("docker", "network", "disconnect", f"ctf-team-{team}", GATEWAY)
    assert wait_for(lambda: fetch(inst["port"])[0] == 200, 10)
    stop(spawner, "sample-basic", team)


def test_containerized_spawner(docker_env, sole_spawner):
    """The real image, with the socket mount and labs mount the README prescribes."""
    sh("docker", "build", "-q", "-t", "ctf-spawner:latest", str(ROOT), timeout=600)
    name = "ctf-test-spawner"
    sock = "/var/run/docker.sock"
    sh("docker", "run", "-d", "--name", name, "--network", PUBLIC_NET, "--read-only",
       "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
       "-v", f"{sock}:{sock}", "-v", f"{LABS}:/srv/labs:ro",
       "-e", f"CTF_SPAWNER_TOKEN={TOKEN}", "-e", f"CTF_GATEWAY_CONTAINER={GATEWAY}",
       "-e", f"CTF_PORT_MAX={PORT_MAX}",
       "ctf-spawner:latest")

    def call(method, path, body=None):
        script = (
            "import json,sys,urllib.request,urllib.error\n"
            "m,p,b=sys.argv[1],sys.argv[2],sys.argv[3]\n"
            "r=urllib.request.Request('http://127.0.0.1:9000'+p,data=b.encode() if b else None,method=m)\n"
            f"r.add_header('X-Spawner-Token','{TOKEN}');r.add_header('Content-Type','application/json')\n"
            "try:\n  x=urllib.request.urlopen(r,timeout=120);print(x.status,x.read().decode())\n"
            "except urllib.error.HTTPError as e:\n  print(e.code,e.read().decode())\n")
        out = sh("docker", "exec", name, "python", "-c", script, method, path,
                 json.dumps(body) if body is not None else "", timeout=150).stdout
        code, _, text = out.partition(" ")
        return int(code), json.loads(text)

    team = TEAM_BASE + 13
    try:
        assert wait_for(lambda: sh("docker", "exec", name, "python", "-c",
                                   "import urllib.request;urllib.request.urlopen('http://127.0.0.1:9000/healthz')",
                                   check=False).returncode == 0, 20)
        assert call("GET", "/labs") == (200, {"labs": ["sample-basic", "sample-broken", "sample-private"]})
        t0 = time.monotonic()
        code, inst = call("POST", "/instances", {"lab": "sample-private", "team_id": team,
                                                 "flags": {"main": FLAG_B}, "lifetime_seconds": 300})
        TIMINGS.setdefault("start (containerised spawner, 2 services)", []).append(time.monotonic() - t0)
        assert code == 200, inst
        assert f"flag={FLAG_B}" in fetch(inst["port"])[1]
        t0 = time.monotonic()
        assert call("DELETE", f"/instances/sample-private/{team}") == (200, {"ok": True})
        TIMINGS.setdefault("stop (containerised spawner, 2 services)", []).append(time.monotonic() - t0)
        assert project_containers(f"ctf-sample-private-t{team}") == []
        assert not network_exists(f"ctf-team-{team}")
        # end-of-event clean-up command
        assert call("POST", "/instances", {"lab": "sample-basic", "team_id": team,
                                           "flags": {"main": FLAG_A}, "lifetime_seconds": 300})[0] == 200
        out = sh("docker", "exec", name, "python", "-m", "spawner", "cleanup").stdout
        assert f"ctf-sample-basic-t{team}" in out
        assert project_containers(f"ctf-sample-basic-t{team}") == []
        assert not network_exists(f"ctf-team-{team}")
    finally:
        logs = sh("docker", "logs", name, check=False)
        print(logs.stdout[-2000:], logs.stderr[-2000:])
        sh("docker", "rm", "-f", name, check=False)


def test_zz_report_timings():
    print("\nTIMINGS (seconds)")
    for k, v in TIMINGS.items():
        print(f"  {k}: n={len(v)} min={min(v):.2f} median={sorted(v)[len(v) // 2]:.2f} max={max(v):.2f}")
