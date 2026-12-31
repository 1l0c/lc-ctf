#!/usr/bin/env python3
"""End-to-end test for the shared admin bot (labs/_base/bot). Standard library only; needs Docker.

    python3 labs/_base/bot/tests/test_bot.py

Builds the bot and a demo lab (tests/demo), starts them like the spawner starts a lab (project
ctf-bot-demo-t9130, team network ctf-team-9130 created internal with the host address
inhibited, public port 20130, no published ports), and checks:

  - hardening and networks of the bot container; no browser running while idle;
  - the bot logs in with a per-start password the app passes in POST /visit, and visits pages
    on the public origin http://127.0.0.1:20130 (and on other public host names and IPs);
  - a script on the page runs with the admin's session and calls the app's API with relative
    and absolute public URLs; the HttpOnly cookie is not visible to it;
  - a state-changing GET is triggered by a visit (link and <img>), and a cross-site page gets
    the browser's real SameSite=Lax behaviour;
  - other origins and schemes are refused by the API and, inside the browser, by the proxy;
  - the bot cannot reach the host, the internet, the team network or its own API;
  - queue limit, rate limit, hard timeout, and pages that hang, eat memory or open popups;
  - idle memory, peak memory, peak process count and per-visit time; teardown.
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
BOT_DIR = TESTS.parent
sys.path.insert(0, str(BOT_DIR.parent))

import labtest  # noqa: E402

TEAM, PORT = 9130, 20130
PROJECT = f"ctf-bot-demo-t{TEAM}"
NETWORK = f"ctf-team-{TEAM}"
ALIAS = f"p{PORT}"
PUBLIC = f"127.0.0.1:{PORT}"
BOT_IMAGE = "ctf-lab-bot:latest"
APP_IMAGE = "ctf-lab-bot-demo:latest"
INHIBIT = "com.docker.network.bridge.inhibit_ipv4"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", str(TESTS / "compose.yml")]
RATE = 6          # BOT_RATE_PER_MINUTE default
VISIT_TIMEOUT = 30  # BOT_VISIT_TIMEOUT default


def env():
    import os
    e = dict(os.environ)
    e.update({"CTF_FLAGS": "{}", "CTF_TEAM_ID": str(TEAM), "CTF_NETWORK": NETWORK,
              "CTF_ALIAS": ALIAS, "CTF_PUBLIC_PORT": str(PORT)})
    return e


def compose(*args, check=True, timeout=300):
    return labtest.run(COMPOSE + list(args), env=env(), check=check, timeout=timeout)


def container(service):
    return compose("ps", "-q", service).stdout.strip()


def client(ops):
    r = labtest.run(["docker", "run", "--rm", "--name", f"{PROJECT}-client", "--network", NETWORK,
                     "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                     "--user", labtest.LAB_UID, "-v", f"{TESTS}:/check:ro",
                     "--entrypoint", "python", APP_IMAGE, "/check/client.py",
                     f"http://{ALIAS}:8000", json.dumps(ops)], check=False, timeout=400)
    if r.returncode != 0:
        raise RuntimeError(r.stdout + r.stderr)
    return json.loads(r.stdout)


def exec_py(cid, code, *args):
    r = labtest.run(["docker", "exec", "-i", cid, "python", "-", *args], input=code, check=False)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": r.stdout + r.stderr}


def bot_log(visit_id):
    out = labtest.run(["docker", "logs", container("bot")]).stdout
    for line in out.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("visit") == visit_id:
            return obj
    return {}


PROC_SCAN = r"""
import json, os
names = []
for pid in os.listdir('/proc'):
    if pid.isdigit():
        try:
            names.append(open(f'/proc/{pid}/cmdline', 'rb').read().split(b'\0')[0].decode().rsplit('/', 1)[-1])
        except OSError:
            pass
print(json.dumps(sorted(n for n in names if n)))
"""

CGROUP = r"""
import json
out = {}
for f in ('memory.current', 'memory.peak', 'pids.current', 'pids.peak'):
    try:
        out[f] = int(open('/sys/fs/cgroup/' + f).read().split()[0])
    except (OSError, ValueError):
        out[f] = None
print(json.dumps(out))
"""

# Direct calls to the bot API from the app container (the only thing that can reach it).
API_CHECK = r"""
import json, sys, urllib.request, urllib.error
def post(body, ctype='application/json', raw=None):
    data = raw if raw is not None else json.dumps(body).encode()
    req = urllib.request.Request('http://bot.internal:8080/visit', data=data, method='POST',
                                 headers={'Content-Type': ctype})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return [r.status, json.loads(r.read())]
    except urllib.error.HTTPError as e:
        return [e.code, json.loads(e.read())]
def get(path):
    try:
        with urllib.request.urlopen('http://bot.internal:8080' + path, timeout=5) as r:
            return [r.status, json.loads(r.read())]
    except urllib.error.HTTPError as e:
        return [e.code, json.loads(e.read())]
out = {'urls': {}}
for u in json.loads(sys.argv[1]):
    out['urls'][u] = post({'url': u})
out['bad_origin'] = post({'url': '/x', 'origin': 'evil.example:20131'})
out['bad_origin_scheme'] = post({'url': '/x', 'origin': 'https://127.0.0.1:20130'})
out['form_encoded'] = post(None, 'application/x-www-form-urlencoded', b'url=/x')
out['too_large'] = post({'url': '/' + 'a' * 9000})
out['not_object'] = post(None, raw=b'[1]')
out['login_not_strings'] = post({'url': '/x', 'login': {'password': 1}})
out['unknown_id'] = get('/status?id=999')
out['status'] = get('/status')
print(json.dumps(out))
"""

REJECTED_URLS = [
    "file:///etc/passwd",
    "javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "chrome://version",
    "about:blank",
    "view-source:http://127.0.0.1:20130/",
    "https://127.0.0.1:20130/",
    "ftp://127.0.0.1:20130/",
    "http://127.0.0.1:20131/",          # another lab instance's port
    "http://127.0.0.1/",
    "http://example.com/",
    "http://app.internal:8000/",        # the private name of the app
    "http://bot.internal:8080/status",  # the bot itself
    "//evil.example:20130/",
    "http://admin@127.0.0.1:20130/",
    "http://127.0.0.1:20130@evil.example/",
    "http://127.1:20130/",
    "http://0x7f000001:20130/",
    "http://017700000001:20130/",
    "http://example.0x7f:20130/",
    "http://127.000.0.1:20130/",
    "http://127.0.0.1:20130/a b",
    "http://127.0.0.1:20130\\@evil.example/",
    "",
]

# resolve_target with BOT_PUBLIC_HOSTS set (runs in the bot image with no network).
UNIT = r"""
import json, sys
sys.path.insert(0, '/srv/bot')
import server
server.CFG = server.Config()
out = {}
for u in ['http://ctf.example:20130/x', 'http://CTF.example:20130/x', 'http://other.example:20130/x',
          'http://10.1.2.3:20130/x', '/x', 'http://exploit.test:20130/p']:
    try:
        url, origin, routes = server.resolve_target(u, None)
        out[u] = {'url': url, 'origin': origin, 'routes': sorted(routes)}
    except server.BadRequest as e:
        out[u] = 'rejected: ' + str(e)
print(json.dumps(out))
"""


def xss_page(host):
    """Stored payload: steals an admin-only value and posts it back, relative and absolute."""
    others = ["http://1.1.1.1/", "http://example.com/", "http://app.internal:8000/healthz",
              "http://127.0.0.1:8080/status", "http://bot.internal:8080/status",
              f"http://127.0.0.1:{PORT + 1}/", f"http://{ALIAS}:8000/", "https://127.0.0.1:20130/"]
    return f"""<!doctype html><title>comment</title>
<img src="/promote?user=bob">
<script>
(async () => {{
  const note = (t) => fetch('/api/notes', {{method: 'POST', body: t}});
  const s = (await (await fetch('/api/secret')).json()).secret;
  await note('rel:' + s);
  await fetch('http://{host}/api/notes', {{method: 'POST', body: 'abs:' + s}});
  await note('origin:' + location.origin + ' cookie-visible:' + document.cookie.includes('bot-demo_session'));
  for (const u of {json.dumps(others)}) {{
    try {{ await fetch(u, {{mode: 'no-cors', method: 'POST', body: '{{"url": "/promote?user=mallory"}}'}}); }} catch (e) {{}}
  }}
  await note('finished');
}})();
</script>"""


CROSS_SITE_PAGE = f"""<!doctype html><title>attacker</title>
<img src="http://127.0.0.1:{PORT}/promote?user=dave">
<script>setTimeout(() => {{ location = 'http://127.0.0.1:{PORT}/promote?user=erin'; }}, 1000);</script>"""

DOS_PAGES = {
    "busy loop": "<script>while (true) {}</script>",
    "memory bomb": "<script>const a = []; for (;;) a.push(new Array(1e6).fill(Math.random()));</script>",
    "popup bomb": "<script>for (let i = 0; i < 200; i++) window.open('/?' + i);</script>",
    "target=_blank bomb": "<body><script>for (let i = 0; i < 100; i++) { const a = "
                          "document.createElement('a'); a.href = '/?' + i; a.target = '_blank'; "
                          "document.body.appendChild(a); a.click(); }</script>",
}


def host_ipv4_addresses():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True).stdout
    return [line.split()[3].split("/")[0] for line in out.splitlines()
            if not line.split()[3].startswith("127.")]


class Rate:
    """Keeps the test under the bot's own rate limit (6 accepted visits per rolling minute)."""

    def __init__(self):
        self.accepted = []

    def before(self, n=1):
        now = time.monotonic()
        self.accepted = [t for t in self.accepted if now - t < 61]
        while len(self.accepted) + n > RATE:
            time.sleep(61 - (now - self.accepted[0]) + 0.5)
            now = time.monotonic()
            self.accepted = [t for t in self.accepted if now - t < 61]

    def record(self, n=1):
        self.accepted += [time.monotonic()] * n


def main():
    t = labtest.Checker()
    rate = Rate()
    m = {}

    t.section("build")
    start = time.monotonic()
    labtest.run(["docker", "compose", "-f", str(TESTS / "compose.yml"), "build", "-q"],
                env=env(), timeout=1800)
    m["build_s"] = round(time.monotonic() - start, 1)
    m["bot_image_mb"] = round(int(labtest.run(["docker", "image", "inspect", "-f", "{{.Size}}",
                                               BOT_IMAGE]).stdout) / 1e6)
    files = labtest.run(["docker", "run", "--rm", "--name", "ctf-bot-demo-ls", "--network", "none",
                         "--entrypoint", "ls", BOT_IMAGE, "/srv/bot"]).stdout.split()
    t.check(sorted(f for f in files if f.endswith(".py")) == ["proxy.py", "server.py", "visit.py"]
            and "tests" not in files and "README.md" not in files,
            "bot image holds only server.py, visit.py, proxy.py", str(files))
    version = labtest.run(["docker", "run", "--rm", "--name", "ctf-bot-demo-ver", "--network",
                           "none", "--entrypoint", "sh", BOT_IMAGE, "-c",
                           "/opt/pw-browsers/chromium_headless_shell-*/chrome-*/chrome-headless-shell"
                           " --version; pip show playwright | grep ^Version"]).stdout
    m["browser"] = " / ".join(version.split("\n")[:2])

    t.section("unit: origin rules with BOT_PUBLIC_HOSTS set")
    r = labtest.run(["docker", "run", "--rm", "-i", "--name", "ctf-bot-demo-unit", "--network", "none",
                     "--read-only", "--user", labtest.LAB_UID, "-e", "BOT_PUBLIC_PORT=20130",
                     "-e", "BOT_PUBLIC_HOSTS=ctf.example",
                     "-e", "BOT_EXTRA_ORIGINS=http://exploit.test:20130=app.internal:8000",
                     "--entrypoint", "python", BOT_IMAGE, "-"], input=UNIT)
    unit = json.loads(r.stdout)
    t.check(unit["http://ctf.example:20130/x"]["routes"] == ["ctf.example:20130", "exploit.test:20130"]
            and unit["/x"]["url"] == "http://ctf.example:20130/x",
            "listed public host is accepted; a bare path goes to it", json.dumps(unit))
    t.check(unit["http://CTF.example:20130/x"]["origin"] == "http://ctf.example:20130",
            "host name is compared case-insensitively")
    t.check(str(unit["http://other.example:20130/x"]).startswith("rejected")
            and str(unit["http://10.1.2.3:20130/x"]).startswith("rejected"),
            "a host not in BOT_PUBLIC_HOSTS is rejected")
    t.check(unit["http://exploit.test:20130/p"]["origin"] == "http://ctf.example:20130",
            "opted-in extra origin is accepted; the admin logs in on the lab origin")

    try:
        t.section("start like the spawner")
        compose("down", "-v", "--remove-orphans", check=False)
        labtest.run(["docker", "network", "rm", NETWORK], check=False)
        labtest.run(["docker", "network", "create", "--internal", "-o", f"{INHIBIT}=true", NETWORK])
        start = time.monotonic()
        compose("up", "-d", "--no-build", "--pull", "never", "--wait", timeout=180)
        m["up_to_healthy_s"] = round(time.monotonic() - start, 2)
        app, bot = container("app"), container("bot")
        t.check(bool(app) and bool(bot), "app and bot are running and healthy")
        cfg = json.loads(labtest.run(["docker", "inspect", bot]).stdout)[0]
        host = cfg["HostConfig"]
        private_net = f"{PROJECT}_bot"
        t.check(host["ReadonlyRootfs"] and "/tmp" in (host.get("Tmpfs") or {})
                and host["CapDrop"] == ["ALL"] and "no-new-privileges:true" in host["SecurityOpt"]
                and host["Memory"] == 512 * 1024 * 1024 and host["NanoCpus"] == 1_000_000_000
                and host["PidsLimit"] == 256 and cfg["Config"]["User"] == "10001:10001"
                and not host.get("PortBindings") and host["RestartPolicy"]["Name"] in ("", "no"),
                "bot: read-only, tmpfs, caps dropped, no-new-privileges, 512m/1 CPU/256 pids, "
                "user 10001, no ports")
        t.check(sorted(cfg["NetworkSettings"]["Networks"]) == [private_net],
                f"bot is on {private_net} only, not on the team network",
                str(sorted(cfg["NetworkSettings"]["Networks"])))
        env_names = [e.split("=", 1)[0] for e in cfg["Config"]["Env"]]
        t.check("CTF_FLAGS" not in env_names and not any("PASSWORD" in n for n in env_names),
                "bot environment has no flag and no password", str(env_names))
        net = json.loads(labtest.run(["docker", "network", "inspect", private_net]).stdout)[0]
        t.check(net["Internal"] and net["Options"].get(INHIBIT) == "true",
                "private network is internal with the host address inhibited", str(net["Options"]))

        t.section("idle")
        time.sleep(3)
        procs = exec_py(bot, PROC_SCAN)
        t.check(not any("chrom" in p or p == "node" for p in procs),
                "no browser or driver process while idle", str(procs))
        m["idle_bot_memory"] = labtest.run(["docker", "stats", "--no-stream", "--format",
                                            "{{.MemUsage}}", bot]).stdout.strip()
        m["idle_bot_cgroup"] = exec_py(bot, CGROUP)

        t.section("isolation of the bot container")
        host_ips = host_ipv4_addresses()
        team_ip = json.loads(labtest.run(["docker", "inspect", app]).stdout)[0][
            "NetworkSettings"]["Networks"][NETWORK]["IPAddress"]
        targets = ([f"{ip}:22" for ip in host_ips] + ["1.1.1.1:443",
                   "8.8.8.8:53", "example.com:80", f"{team_ip}:8000", f"{ALIAS}:8000",
                   "ctf-gateway:20000"])
        seen = exec_py(bot, (TESTS / "reach.py").read_text(), *targets)
        t.check(len(seen) == len(targets) and all(v != "open" for v in seen.values()),
                f"bot cannot reach the host ({len(host_ips)} addresses), the internet, DNS, the "
                "team network or the gateway", json.dumps(seen))
        t.check(exec_py(bot, (TESTS / "reach.py").read_text(), "app.internal:8000")
                == {"app.internal:8000": "open"}, "bot reaches app.internal:8000")
        bot_ip = net["Containers"][bot]["IPv4Address"].split("/")[0] if bot in net["Containers"] \
            else next(c["IPv4Address"].split("/")[0] for k, c in net["Containers"].items()
                      if k.startswith(bot[:12]))
        r = labtest.run(["docker", "run", "--rm", "-i", "--name", f"{PROJECT}-reach",
                         "--network", NETWORK, "--read-only", "--cap-drop", "ALL", "--user",
                         labtest.LAB_UID, "--entrypoint", "python", APP_IMAGE, "-",
                         "bot.internal:8080", f"{bot_ip}:8080", "bot:8080"],
                        input=(TESTS / "reach.py").read_text(), check=False)
        reach = json.loads(r.stdout)
        t.check(all(v != "open" for v in reach.values()),
                "bot API is not reachable from the team network", r.stdout)

        t.section("API: other origins and schemes are refused")
        api = exec_py(app, API_CHECK, json.dumps(REJECTED_URLS))
        bad = {u: v for u, v in api["urls"].items() if v[0] != 400}
        t.check(not bad, f"all {len(REJECTED_URLS)} foreign, non-http or malformed URLs get 400",
                json.dumps(bad))
        t.check(api["bad_origin"][0] == 400 and api["bad_origin_scheme"][0] == 400,
                "an origin hint that is not the lab's origin is refused")
        t.check(api["form_encoded"][0] == 415 and api["too_large"][0] == 413
                and api["not_object"][0] == 400 and api["login_not_strings"][0] == 400,
                "non-JSON, oversized and malformed bodies are refused",
                json.dumps({k: api[k] for k in ("form_encoded", "too_large", "not_object",
                                                "login_not_strings")}))
        t.check(api["unknown_id"][0] == 404 and api["status"][1]["state"] == "idle"
                and api["status"][1]["visits"] == [],
                "refused URLs create no visit; status is idle", json.dumps(api["status"]))

        t.section("visit 1: stored XSS on the public origin 127.0.0.1:20130")
        rate.before()
        page_id, report = client([{"op": "page", "html": xss_page(PUBLIC)},
                                  {"op": "report", "url": "/p/1"}])
        rate.record()
        t.check(report[0] == 202 and report[1]["state"] == "queued",
                "POST /report -> bot accepts a bare path (queued)", str(report))
        vid = report[1]["id"]
        visit, status, state = client([{"op": "wait", "id": vid}, {"op": "status"},
                                       {"op": "state"}])
        t.check(visit["state"] == "done" and visit["reason"] == "visited (HTTP 200)"
                and visit["url"] == f"http://{PUBLIC}/p/{page_id}",
                "status: done, 'visited (HTTP 200)', on the public URL", json.dumps(visit))
        t.check(status["state"] == "done" and status["queued"] == 0, "GET /status shows the last visit")
        notes = [n["text"] for n in state["notes"] if n["by"] == "admin"]
        secret = state["secret"]
        t.check(f"rel:{secret}" in notes, "script read an admin-only API and posted it back "
                "with a relative URL", str(notes))
        t.check(f"abs:{secret}" in notes, f"... and with the absolute public URL http://{PUBLIC}/")
        t.check(f"origin:http://{PUBLIC} cookie-visible:false" in notes,
                "page origin is the public origin; the HttpOnly session cookie is not readable")
        t.check("bob" in state["promoted"], "<img src=/promote?user=bob> ran as admin (GET with cookie)")
        t.check("mallory" not in state["promoted"], "page could not make the bot queue a visit")
        log = bot_log(vid)
        blocked = set(log.get("debug", {}).get("blocked", []))
        expected = {"1.1.1.1:80", "example.com:80", "app.internal:8000", "127.0.0.1:8080",
                    "bot.internal:8080", f"127.0.0.1:{PORT + 1}", f"{ALIAS}:8000",
                    "CONNECT 127.0.0.1:20130"}
        t.check(expected <= blocked, "proxy refused every other origin the page tried "
                "(internet, app's private name, bot API, other port, team alias, https)",
                f"blocked={sorted(blocked)}")
        app_hosts = {e["host"] for e in state["log"] if e["xff"] == "127.0.0.1"}
        t.check(app_hosts == {PUBLIC}, f"every bot request reached the app with Host {PUBLIC}",
                str(app_hosts))
        t.check(log.get("debug", {}).get("login_check_status") == 200,
                "login: form with CSRF token, password passed per visit, /api/me returned 200")
        m["visit1_timing"] = log.get("timing")
        m["visit1_status_duration_s"] = visit["duration_s"]
        cg = exec_py(bot, CGROUP)
        m["after_visit1_cgroup"] = cg

        t.section("visit 2: lab 15 style link to a state-changing GET")
        rate.before()
        report = client([{"op": "report", "url": f"http://{PUBLIC}/promote?user=carol"}])[0]
        rate.record()
        visit, state = client([{"op": "wait", "id": report[1]["id"]}, {"op": "state"}])
        t.check(visit["state"] == "done" and "carol" in state["promoted"],
                "visiting the link promoted carol", json.dumps(visit))

        t.section("visits 3 and 4: public host is not 127.0.0.1")
        for host in (f"ctf.example:{PORT}", f"10.20.30.40:{PORT}"):
            rate.before()
            seen_before = len(client([{"op": "state"}])[0]["log"])
            pid = client([{"op": "page", "html": xss_page(host), "host": host}])[0]
            report = client([{"op": "report", "url": f"http://{host}/p/{pid}", "host": host}])[0]
            rate.record()
            visit, state = client([{"op": "wait", "id": report[1]["id"]}, {"op": "state"}])
            notes = [n["text"] for n in state["notes"] if n["by"] == "admin"]
            t.check(visit["state"] == "done" and f"abs:{state['secret']}" in notes[-4:]
                    and f"origin:http://{host} cookie-visible:false" in notes,
                    f"http://{host}: login, relative and absolute calls work under that origin",
                    json.dumps(visit) + str(notes[-4:]))
            hosts = {e["host"] for e in state["log"][seen_before:] if e["xff"] == "127.0.0.1"}
            t.check(hosts == {host}, f"... and the app saw Host {host}", str(hosts))

        t.section("visit 5: cross-site attacker page (opted-in origin exploit.test)")
        rate.before()
        pid = client([{"op": "page", "html": CROSS_SITE_PAGE}])[0]
        report = client([{"op": "report", "url": f"http://exploit.test:{PORT}/p/{pid}"}])[0]
        rate.record()
        visit, state = client([{"op": "wait", "id": report[1]["id"]}, {"op": "state"}])
        dave = [e for e in state["log"] if e["path"] == "/promote?user=dave"]
        t.check(visit["state"] == "done" and "erin" in state["promoted"],
                "cross-site top-level navigation carries the Lax cookie (erin promoted)",
                json.dumps(visit) + str(state["promoted"]))
        t.check(dave and dave[0]["user"] is None and "dave" not in state["promoted"],
                "cross-site <img> GET arrives without the cookie (SameSite=Lax, like a real browser)",
                str(dave))

        t.section("rate limit and queue limit")
        rate.before(RATE)
        page = client([{"op": "page", "html": "<p>hello</p>"}])[0]
        res = client([{"op": "report", "url": f"/p/{page}"} for _ in range(4)])
        codes = [r[0] for r in res]
        t.check(codes == [202, 202, 202, 429] and res[3][1]["error"] == "queue_full",
                "3 visits queue, the 4th is refused with queue_full", str(res))
        rate.record(3)
        ids = [r[1]["id"] for r in res[:3]]
        start = time.monotonic()
        mid = client([{"op": "status"}])[0]
        states = {v["id"]: v["state"] for v in mid["visits"] if v["id"] in ids}
        t.check(sorted(states.values()) in (["queued", "queued", "visiting"],
                                            ["done", "queued", "visiting"]),
                "one visit at a time: the others wait in the queue", str(states))
        done = client([{"op": "wait", "id": i, "timeout": 120} for i in ids])
        m["three_queued_visits_s"] = round(time.monotonic() - start, 1)
        t.check(all(v["state"] == "done" for v in done), "the queued visits all complete")
        # Three more, one at a time (so the queue limit does not apply): the 7th in a minute
        # is refused by the rate limit.
        res = []
        for _ in range(2):
            r = client([{"op": "report", "url": f"/p/{page}"}])[0]
            res.append(r)
            client([{"op": "wait", "id": r[1]["id"], "timeout": 60}])
        res += client([{"op": "report", "url": f"/p/{page}"} for _ in range(2)])
        t.check([r[0] for r in res] == [202, 202, 202, 429]
                and res[3][1]["error"] == "rate_limited" and res[3][1]["retry_after"] > 0,
                f"after {RATE} accepted visits in a minute the next is rate_limited", str(res))
        rate.record(3)
        client([{"op": "wait", "id": res[2][1]["id"], "timeout": 60}])

        t.section("pages that try to exhaust the bot")
        for name, html in DOS_PAGES.items():
            rate.before()
            pid = client([{"op": "page", "html": html}])[0]
            start = time.monotonic()
            report = client([{"op": "report", "url": f"/p/{pid}"}])[0]
            rate.record()
            visit = client([{"op": "wait", "id": report[1]["id"], "timeout": VISIT_TIMEOUT + 30}])[0]
            took = round(time.monotonic() - start, 1)
            m[f"dos_{name.replace(' ', '_')}"] = {"state": visit["state"], "reason": visit["reason"],
                                                  "s": took}
            time.sleep(1)
            procs = exec_py(bot, PROC_SCAN)
            health = exec_py(app, "import urllib.request, json; print(json.dumps(urllib.request."
                             "urlopen('http://bot.internal:8080/healthz', timeout=3).status))")
            t.check(visit["state"] in ("done", "failed") and took <= VISIT_TIMEOUT + 5
                    and not any("chrom" in p for p in procs) and health == 200,
                    f"{name}: visit ends within the hard timeout ({visit['state']}: "
                    f"{visit['reason']}, {took}s), no browser left, bot healthy",
                    json.dumps(visit) + str(procs))
        state = client([{"op": "state"}])[0]
        t.check(isinstance(state, dict), "the app still answers after the DoS pages")

        t.section("measurements")
        time.sleep(3)
        m["bot_cgroup_after_all"] = exec_py(bot, CGROUP)
        m["idle_bot_memory_after_all"] = labtest.run(["docker", "stats", "--no-stream", "--format",
                                                      "{{.MemUsage}}", bot]).stdout.strip()
        procs = exec_py(bot, PROC_SCAN)
        t.check(not any("chrom" in p or p == "node" for p in procs),
                "idle again: no browser or driver process", str(procs))
        oom = labtest.run(["docker", "exec", bot, "grep", "^oom_kill ",
                           "/sys/fs/cgroup/memory.events"]).stdout.split()[-1]
        m["cgroup_oom_kills"] = oom
        info = json.loads(labtest.run(["docker", "inspect", bot]).stdout)[0]["State"]
        t.check(oom == "0" and not info["OOMKilled"] and info["Running"],
                "no process in the bot was ever OOM-killed; the container is still running",
                f"oom_kill={oom} {info}")
    finally:
        t.section("teardown")
        compose("down", "-v", "--remove-orphans", check=False)
        labtest.run(["docker", "network", "rm", NETWORK], check=False)

    leftovers = labtest.list_ctf_resources("ctf-bot-demo") + labtest.list_ctf_resources(NETWORK)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in m.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
