#!/usr/bin/env python3
"""End-to-end smoke test of a running CTF platform (standard library only).

    docker compose up -d --wait
    python3 scripts/smoke.py [--base http://127.0.0.1:8080] [--lab price-tag] [--reset]

Talks to the platform over real HTTP like a browser (CSRF cookie and header, Origin), as the
facilitator (Django admin login) and as two throw-away teams, and checks: the SPA and deep
links, CSRF, staff login, the event start, team creation, the lab list and page, starting an
instance and reaching it through the gateway (including a browser-style form POST), solving it
with the lab's solve.py, flags (own, wrong, another team's), guiding questions, the fix
question lock, hints, extend/restart/stop, the instance limit, the score on the leaderboard,
and network isolation of lab containers (needs the `docker` CLI on this host).

It cleans up after itself: the smoke teams are deleted (which stops their instances) and an
event that was PENDING before the run is reset to PENDING. A RUNNING event is left running;
scores of real teams are not touched. With --reset, the event is reset to PENDING first (this
wipes all completions; needed when it is PAUSED or ENDED). Exit code 0 only if every check passed.
"""

import argparse
from collections import Counter
import http.cookiejar
import json
import math
import re
import secrets
import socket
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT_LABS = ["remember-me", "notes", "downloads"]  # spare labs for the instance limit check

RESULTS: list[tuple[str, str, str]] = []  # (status, name, detail)
METRICS: dict[str, str] = {}


def check(name: str, ok: bool, detail: str = "") -> bool:
    status = "PASS" if ok else "FAIL"
    RESULTS.append((status, name, detail))
    print(f"[{status}] {name}" + (f": {detail}" if detail else ""), flush=True)
    return ok


def skip(name: str, detail: str) -> None:
    RESULTS.append(("SKIP", name, detail))
    print(f"[SKIP] {name}: {detail}", flush=True)


class Fatal(Exception):
    """A failure that makes the remaining checks meaningless."""


def require(name: str, ok: bool, detail: str = "") -> None:
    if not check(name, ok, detail):
        raise Fatal(name)


# --- HTTP ---------------------------------------------------------------------------------


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Response:
    def __init__(self, status: int, headers, body: bytes, url: str):
        self.status, self.headers, self.body, self.url = status, headers, body, url

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.body)


class Browser:
    """A cookie jar plus browser-like headers for one origin."""

    def __init__(self, base: str, follow_redirects: bool = True):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        handlers = [urllib.request.HTTPCookieProcessor(self.jar)]
        if not follow_redirects:
            handlers.append(NoRedirect())
        self.opener = urllib.request.build_opener(*handlers)

    def cookie(self, name: str) -> str | None:
        for c in self.jar:
            if c.name == name:
                return c.value
        return None

    def request(self, method: str, url: str, data: bytes | None = None, headers: dict | None = None,
                timeout: float = 30) -> Response:
        if not url.startswith("http"):
            url = self.base + url
        req = urllib.request.Request(url, data=data, method=method, headers={
            "User-Agent": "ctf-smoke/1.0", "Accept": "*/*", **(headers or {})})
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return Response(resp.status, resp.headers, resp.read(), resp.geturl())
        except urllib.error.HTTPError as err:
            return Response(err.code, err.headers, err.read(), url)

    def get(self, url: str, **kw) -> Response:
        return self.request("GET", url, **kw)

    def post_form(self, url: str, fields: dict, origin: str | None = None, referer: str | None = None) -> Response:
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if origin:
            headers["Origin"] = origin
        if referer:
            headers["Referer"] = referer
        return self.request("POST", url, urllib.parse.urlencode(fields).encode(), headers)


class Platform(Browser):
    """GraphQL client that does CSRF like the SPA: GET /api/csrf/, then X-CSRFToken + Origin."""

    def csrf(self) -> str:
        resp = self.get("/api/csrf/")
        if resp.status != 200:
            raise Fatal(f"GET /api/csrf/ returned {resp.status}")
        return resp.json()["csrfToken"]

    def gql_raw(self, query: str, variables: dict | None = None, token: str | None = "auto",
                origin: str | None = "auto") -> Response:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token == "auto":
            token = self.cookie("ctf_platform_csrf") or self.csrf()
        if token:
            headers["X-CSRFToken"] = token
        if origin == "auto":
            origin = self.base
        if origin:
            headers["Origin"] = origin
            headers["Referer"] = self.base + "/"
        body = json.dumps({"query": query, "variables": variables or {}}).encode()
        return self.request("POST", "/graphql", body, headers, timeout=150)

    def gql(self, query: str, variables: dict | None = None) -> dict:
        resp = self.gql_raw(query, variables)
        if resp.status != 200:
            raise Fatal(f"GraphQL HTTP {resp.status}: {resp.text[:300]}")
        payload = resp.json()
        if payload.get("errors"):
            raise Fatal(f"GraphQL errors: {payload['errors']}")
        return payload["data"]


# --- GraphQL documents ----------------------------------------------------------------------

Q_VIEWER = "query { viewer { isStaff team { id name score rank } } event { state registeredTeams remainingSeconds } }"
Q_LABS = "query { labs { slug title enabled } }"
INSTANCE = "instance { state url port remainingSeconds expiresAt }"
Q_LAB = """query($slug: String!) { lab(slug: $slug) {
  slug title description solution teamPoints tasksDone tasksTotal
  sourceFiles { path content language }
  %s
  stages { key title value solves flagCaptured hintTaken hint hintCost
    tasks { id kind prompt formatHint points done locked canAttempt cooldownSeconds explanation
      options { id diff why correct chosen } } }
} }""" % INSTANCE
M_EVENT = "mutation($a: EventAction!) { eventAction(action: $a) { ok error message event { state } } }"
M_CREATE = "mutation($n: String!) { createTeam(name: $n) { ok error message team { id name joinCode } } }"
M_DELETE = "mutation($id: Int!) { deleteTeam(teamId: $id) { ok error message } }"
M_ANSWER = "mutation($t: ID!, $a: String!) { submitAnswer(taskId: $t, answer: $a) { ok error message correct pointsAwarded } }"
M_FIX = "mutation($t: ID!, $o: ID!) { submitFix(taskId: $t, optionId: $o) { ok error message correct pointsAwarded } }"
M_HINT = "mutation($l: String!, $s: String!) { takeHint(labSlug: $l, stageKey: $s) { ok error message hint } }"
M_INST = "mutation($l: String!) { %s(labSlug: $l) { ok error message " + INSTANCE + " } }"
Q_LEADERBOARD = """query { leaderboard { frozen rows { rank teamId teamName score flags fixes hints }
  labs { slug stages { key value solves } } } }"""
Q_CONTROL = """query { control { defaultLifetimeMinutes labs { slug enabled solutionRevealed }
  teams { id name } instances { labSlug teamId port } } }"""
M_SET_LIFETIME = "mutation($m: Int!) { setDefaultLifetime(minutes: $m) { ok error message } }"
M_LAB_ENABLED = "mutation($s: String!, $e: Boolean!) { setLabEnabled(slug: $s, enabled: $e) { ok error message } }"
M_REVEAL = "mutation($s: String!, $r: Boolean!) { setSolutionRevealed(slug: $s, revealed: $r) { ok error message } }"
M_STOP_TEAM = "mutation($l: String!, $t: Int!) { stopTeamInstance(labSlug: $l, teamId: $t) { ok error message } }"
Q_FOREIGN ="query { control { foreignFlags { labSlug stageKey submittedByTeamId ownerTeamId } } }"


def instance_call(client: Platform, op: str, lab: str, retry_cooldown: bool = True) -> dict:
    """start/extend/restart/stopInstance; waits out the 10-second cooldown when asked to."""
    deadline = time.time() + 30
    while True:
        result = client.gql(M_INST % op, {"l": lab})[op]
        if result.get("error") == "cooldown" and retry_cooldown and time.time() < deadline:
            time.sleep(2)
            continue
        return result


def wait_reachable(url: str, timeout: float = 20) -> tuple[int, float]:
    start = time.time()
    status = 0
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                return resp.status, time.time() - start
        except urllib.error.HTTPError as err:
            status = err.code
            if status not in (502, 503, 504):
                return status, time.time() - start
        except OSError:
            pass
        time.sleep(0.25)
    return status, time.time() - start


def run_solve(lab: str, url: str) -> dict:
    proc = subprocess.run([sys.executable, str(ROOT / "labs" / lab / "solve.py"), url],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"solve.py exited {proc.returncode}: {proc.stderr.strip()[-300:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def read_env() -> dict[str, str]:
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                env[key.strip()] = value.strip()
    return env


def docker(*args: str, timeout: float = 30) -> str:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=timeout).stdout


def app_container(lab: str, team_id: int) -> str:
    out = docker("ps", "-q", "--filter", f"label=com.docker.compose.project=ctf-{lab}-t{team_id}",
                 "--filter", "label=com.docker.compose.service=app")
    ids = out.split()
    if len(ids) != 1:
        raise RuntimeError(f"expected one app container for ctf-{lab}-t{team_id}, found {len(ids)}")
    return ids[0]


def container_ips(name: str) -> dict[str, str]:
    data = json.loads(docker("inspect", name))[0]
    return {net: cfg["IPAddress"] for net, cfg in data["NetworkSettings"]["Networks"].items() if cfg.get("IPAddress")}


PROBE = r"""
import json, socket, sys, urllib.request
out = {}
for name, host, port in json.loads(sys.argv[1]):
    try:
        socket.create_connection((host, port), timeout=2).close()
        out[name] = "connected"
    except OSError as exc:
        out[name] = type(exc).__name__
print(json.dumps(out))
"""


def probe_from(container: str, targets: list[tuple[str, str, int]]) -> dict[str, str]:
    out = docker("exec", container, "/usr/bin/env", "-u", "CTF_FLAGS", "python", "-c", PROBE,
                 json.dumps(targets), timeout=120)
    return json.loads(out)


def http_from(container: str, url: str) -> str:
    code = ("import sys, urllib.request, urllib.error\n"
            "try:\n    print(urllib.request.urlopen(sys.argv[1], timeout=3).status)\n"
            "except urllib.error.HTTPError as e:\n    print(e.code)\n"
            "except Exception as e:\n    print(type(e).__name__)\n")
    return docker("exec", container, "/usr/bin/env", "-u", "CTF_FLAGS", "python", "-c", code, url).strip()


# --- the run ---------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8080", help="platform URL")
    parser.add_argument("--lab", default="price-tag", help="guided lab to solve (needs solve.py)")
    parser.add_argument("--reset", action="store_true",
                        help="reset the event to PENDING first (wipes all completions); needed if it is PAUSED or ENDED")
    parser.add_argument("--keep", action="store_true", help="keep the smoke teams and their instances")
    parser.add_argument("--no-docker", action="store_true", help="skip the network isolation checks")
    args = parser.parse_args()

    staff = Platform(args.base)
    teams: list[tuple[Platform, int]] = []
    state: dict = {}
    try:
        run_checks(args, staff, teams, state)
    except Fatal as exc:
        print(f"stopping: {exc}", flush=True)
    except Exception as exc:  # noqa: BLE001 - report and clean up
        check("unexpected error", False, f"{type(exc).__name__}: {exc}")
    finally:
        cleanup(args, staff, teams, state.get("initial"))

    passed = sum(1 for s, _, _ in RESULTS if s == "PASS")
    failed = [n for s, n, _ in RESULTS if s == "FAIL"]
    skipped = sum(1 for s, _, _ in RESULTS if s == "SKIP")
    print()
    for key, value in METRICS.items():
        print(f"metric: {key} = {value}")
    print(f"{passed} passed, {len(failed)} failed, {skipped} skipped")
    for name in failed:
        print(f"  FAILED: {name}")
    return 1 if failed else 0


def run_checks(args, staff: Platform, teams: list, state: dict) -> None:
    base = args.base.rstrip("/")
    lab = args.lab
    spec = tomllib.loads((ROOT / "labs" / lab / "lab.toml").read_text())
    if spec.get("format") != "guided" or len(spec["stages"]) != 1:
        raise Fatal(f"--lab must be a guided lab, {lab} is not")
    stage_spec = spec["stages"][0]

    # 1. SPA, deep link, headers.
    resp = staff.get("/")
    require("SPA loads at /", resp.status == 200 and '<div id="__nuxt">' in resp.text, f"HTTP {resp.status}")
    csp = resp.headers.get("Content-Security-Policy", "")
    check("security headers on the SPA",
          "frame-ancestors 'none'" in csp and resp.headers.get("X-Content-Type-Options") == "nosniff"
          and bool(resp.headers.get("Referrer-Policy")) and "no-store" in resp.headers.get("Cache-Control", ""),
          f"CSP={csp[:60]}... Cache-Control={resp.headers.get('Cache-Control')}")
    resp = staff.get(f"/labs/{lab}")
    check("deep link returns the SPA", resp.status == 200 and '<div id="__nuxt">' in resp.text,
          f"/labs/{lab} -> HTTP {resp.status}")
    asset = re.search(r'src="(/_nuxt/[^"]+\.js)"', staff.get("/").text)
    if asset:
        resp = staff.get(asset.group(1))
        check("hashed assets are served and cached", resp.status == 200 and "immutable" in resp.headers.get("Cache-Control", ""),
              f"{asset.group(1)} -> {resp.status}")

    # 2. CSRF through nginx.
    probe = Platform(base)
    token = probe.csrf()
    check("CSRF cookie set by GET /api/csrf/", bool(token) and probe.cookie("ctf_platform_csrf") is not None)
    resp = probe.gql_raw("query { event { state } }", token=None, origin=None)
    check("POST /graphql without CSRF token is refused", resp.status == 403, f"HTTP {resp.status}")
    resp = probe.gql_raw("query { event { state } }", origin="http://evil.example")
    check("POST /graphql from a foreign Origin is refused", resp.status == 403, f"HTTP {resp.status}")
    resp = probe.gql_raw("query { event { state } }", origin=base)
    require("POST /graphql with token and Origin " + base, resp.status == 200 and "data" in resp.json(),
            f"HTTP {resp.status} {resp.text[:200]}")

    # 3. Facilitator login through /admin/login/.
    password = read_env().get("CTF_ADMIN_PASSWORD")
    if not password:
        raise Fatal("CTF_ADMIN_PASSWORD not found in .env")
    page = staff.get("/admin/login/?next=/admin/")
    match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text)
    require("admin login page", page.status == 200 and match is not None, f"HTTP {page.status}")
    resp = staff.post_form("/admin/login/?next=/admin/", {
        "csrfmiddlewaretoken": match.group(1), "username": "admin", "password": password, "next": "/admin/",
    }, origin=base, referer=f"{base}/admin/login/?next=/admin/")
    check("admin login POST", resp.status == 200 and "/admin/login" not in resp.url, f"HTTP {resp.status} at {resp.url}")
    viewer = staff.gql(Q_VIEWER)
    require("session is staff after admin login", viewer["viewer"]["isStaff"] is True)
    initial_state = state["initial"] = viewer["event"]["state"]
    print(f"event state before the run: {initial_state}, registered teams: {viewer['event']['registeredTeams']}")

    if initial_state != "PENDING" and (args.reset or initial_state != "RUNNING"):
        if not args.reset:
            raise Fatal(f"event is {initial_state}; rerun with --reset (wipes completions) or reset it on the Control page")
        r = staff.gql(M_EVENT, {"a": "RESET"})["eventAction"]
        require("eventAction(RESET)", r["ok"] and r["event"]["state"] == "PENDING", str(r))
        initial_state = state["initial"] = "PENDING"

    # 4. Team A; labs hidden before the start.
    suffix = secrets.token_hex(3)
    team_a = Platform(base)
    r = team_a.gql(M_CREATE, {"n": f"smoke-a-{suffix}"})["createTeam"]
    require("createTeam (team A)", r["ok"] and r["team"]["id"] is not None, str(r))
    team_a_id = int(r["team"]["id"])
    teams.append((team_a, team_a_id))
    if initial_state == "PENDING":
        labs = team_a.gql(Q_LABS)["labs"]
        check("labs is empty for a team before the start", labs == [], f"{len(labs)} lab(s)")
        r = staff.gql(M_EVENT, {"a": "START"})["eventAction"]
        require("eventAction(START) as staff", r["ok"] and r["event"]["state"] == "RUNNING", str(r))
    else:
        skip("labs is empty for a team before the start", "event already RUNNING")
        skip("eventAction(START) as staff", "event already RUNNING")
    r = team_a.gql(M_EVENT, {"a": "PAUSE"})
    check("eventAction refused for a team", r["eventAction"]["ok"] is False, str(r["eventAction"]["error"]))

    # 5. Lab list and lab page.
    on_disk = sorted(p.parent.name for p in (ROOT / "labs").glob("*/lab.toml"))
    labs = sorted(item["slug"] for item in team_a.gql(Q_LABS)["labs"])
    check(f"labs lists the {len(on_disk)} labs", labs == on_disk, f"{len(labs)}: {', '.join(labs)}")
    page = team_a.gql(Q_LAB, {"slug": lab})["lab"]
    files = {f["path"]: f["content"] for f in page["sourceFiles"]}
    check("lab page returns the source files", set(files) == set(spec["source"]) and all(files.values()),
          f"{len(files)} file(s)")
    stage = page["stages"][0]
    tasks = stage["tasks"]
    questions = [t for t in tasks if t["kind"] == "QUESTION"]
    flag_task = next(t for t in tasks if t["kind"] == "FLAG")
    fix_tasks = [t for t in tasks if t["kind"] == "FIX"]
    check("tasks: questions, then the flag, then the fixes",
          [t["kind"] for t in tasks] == ["QUESTION"] * len(stage_spec.get("questions", [])) + ["FLAG"] + ["FIX"] * len(stage_spec.get("fixes", [])))
    check("solution and option verdicts hidden", page.get("solution") is None and
          all(o["correct"] is None and o["why"] is None for t in fix_tasks for o in t["options"] or []),
          "" if page.get("solution") is None else "the solution is revealed: hide it on the Control page")

    # 6. Start an instance; reach it through the gateway.
    t0 = time.time()
    r = instance_call(team_a, "startInstance", lab)
    t_call = time.time() - t0
    inst = r.get("instance") or {}
    require("startInstance returns a running instance", r["ok"] and inst.get("state") == "RUNNING", str(r))
    port, url = inst["port"], inst["url"]
    check("instance port in 20000-20199 and URL on the platform host",
          20000 <= port <= 20199 and url == f"http://{urllib.parse.urlsplit(base).hostname}:{port}", url)
    status, _ = wait_reachable(url + "/")
    METRICS["Start to reachable lab"] = f"{time.time() - t0:.1f} s (startInstance call {t_call:.1f} s)"
    require("lab served through the gateway", status == 200, f"{url}/ -> HTTP {status}")
    again = instance_call(team_a, "startInstance", lab, retry_cooldown=True)
    check("startInstance is idempotent", again["ok"] and (again["instance"] or {}).get("port") == port, str(again.get("error")))

    # 7. Browser-style form POST through the gateway (Origin and Referer are the lab's own URL).
    lab_browser = Browser(url)
    product = lab_browser.get("/products/flag/") if lab == "price-tag" else None
    if product is not None:
        m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', product.text)
        resp = lab_browser.post_form("/products/flag/buy/", {"csrfmiddlewaretoken": m.group(1) if m else "",
                                                              "quantity": "1", "price": "0"},
                                     origin=url, referer=url + "/products/flag/")
        check("browser-style form POST passes the lab's CSRF check",
              resp.status == 200 and re.search(r"FLAG\{[0-9a-f]{32}\}", resp.text) is not None,
              f"HTTP {resp.status}")
        resp = Browser(url).post_form("/products/flag/buy/", {"quantity": "1", "price": "0"},
                                      origin=url, referer=url + "/")
        check("form POST without a CSRF token is refused by the lab", resp.status == 403, f"HTTP {resp.status}")
    else:
        skip("browser-style form POST", "only scripted for price-tag")

    # 8. Guided tasks: fix locked, wrong flag, solve, questions, fix.
    if fix_tasks:
        check("fix question locked before the flag", fix_tasks[0]["locked"] is True)
        # Teams see no options while the fix is locked; take a real option id from the staff view.
        staff_page = staff.gql(Q_LAB, {"slug": lab})["lab"]
        staff_fix = next(t for t in staff_page["stages"][0]["tasks"] if t["kind"] == "FIX")
        check("fix options hidden from the team while locked", not fix_tasks[0]["options"])
        r = team_a.gql(M_FIX, {"t": fix_tasks[0]["id"], "o": staff_fix["options"][0]["id"]})["submitFix"]
        check("submitFix refused before the flag", r["ok"] is False, str(r.get("error")))
    r = team_a.gql(M_ANSWER, {"t": flag_task["id"], "a": "FLAG{" + "0" * 32 + "}"})["submitAnswer"]
    check("wrong flag rejected", r["ok"] is True and r["correct"] is False, str(r))
    flags = run_solve(lab, url)
    flag_a = flags.get(stage_spec["key"], "")
    require("solve.py returns a flag", re.fullmatch(r"FLAG\{[0-9a-f]{32}\}", flag_a) is not None, flag_a)
    # The flag's hint is taken before the flag: a finished task no longer offers its hint.
    r = team_a.gql(M_HINT, {"l": lab, "s": stage_spec["key"]})["takeHint"]
    check("takeHint returns the hint", r["ok"] and r["hint"] == stage_spec["hint"])
    r = team_a.gql(M_ANSWER, {"t": flag_task["id"], "a": flag_a})["submitAnswer"]
    check("submitAnswer accepts the team's flag", r["ok"] and r["correct"] is True, f"points {r.get('pointsAwarded')}")
    by_prompt = {t["prompt"]: t for t in questions}
    for q in stage_spec.get("questions", []):
        task = by_prompt.get(q["prompt"])
        if task is None:
            check(f"question present: {q['prompt'][:40]}", False)
            continue
        r = team_a.gql(M_ANSWER, {"t": task["id"], "a": "definitely-wrong"})["submitAnswer"]
        wrong_ok = r["ok"] and r["correct"] is False
        r = team_a.gql(M_ANSWER, {"t": task["id"], "a": q["answers"][0]})["submitAnswer"]
        check(f"question accepts {q['answers'][0]!r}", wrong_ok and r["ok"] and r["correct"] is True and r["pointsAwarded"] == 10,
              f"wrong rejected={wrong_ok}, points={r.get('pointsAwarded')}")
    page = team_a.gql(Q_LAB, {"slug": lab})["lab"]
    fix_count = 0
    for spec_fix, task in zip(stage_spec.get("fixes", []), [t for t in page["stages"][0]["tasks"] if t["kind"] == "FIX"], strict=False):
        correct_diff = next(o["diff"] for o in spec_fix["options"] if o["correct"])
        option = next((o for o in task["options"] if o["diff"].strip() == correct_diff.strip()), None)
        check("fix question unlocked after the flag", task["locked"] is False and task["canAttempt"] is True)
        if option is None:
            check("correct fix option found by its diff", False)
            continue
        r = team_a.gql(M_FIX, {"t": task["id"], "o": option["id"]})["submitFix"]
        fix_points = {"easy": 100, "medium": 300, "hard": 500, "insane": 700}.get(spec.get("difficulty"), 500) // 5
        check(f"correct fix accepted ({fix_points})", r["ok"] and r["correct"] is True and r["pointsAwarded"] == fix_points, str(r))
        fix_count += r["correct"] is True
        r = team_a.gql(M_FIX, {"t": task["id"], "o": option["id"]})["submitFix"]
        check("fix question allows one attempt only", r["ok"] is False, str(r.get("error")))

    # 9. Team B: own flag and instance; A's flag is foreign.
    team_b = Platform(base)
    r = team_b.gql(M_CREATE, {"n": f"smoke-b-{suffix}"})["createTeam"]
    require("createTeam (team B)", r["ok"], str(r))
    team_b_id = int(r["team"]["id"])
    teams.append((team_b, team_b_id))
    r = instance_call(team_b, "startInstance", lab)
    inst_b = r.get("instance") or {}
    require("team B instance running", r["ok"] and inst_b.get("state") == "RUNNING", str(r))
    check("teams get different instances", inst_b["port"] != port, f"A {port}, B {inst_b['port']}")
    flag_b = run_solve(lab, inst_b["url"]).get(stage_spec["key"], "")
    check("teams get different flags", flag_b != flag_a and flag_b.startswith("FLAG{"))
    page_b = team_b.gql(Q_LAB, {"slug": lab})["lab"]
    flag_task_b = next(t for t in page_b["stages"][0]["tasks"] if t["kind"] == "FLAG")
    r = team_b.gql(M_ANSWER, {"t": flag_task_b["id"], "a": flag_a})["submitAnswer"]
    check("another team's flag rejected", r["ok"] is True and r["correct"] is False, str(r))
    foreign = staff.gql(Q_FOREIGN)["control"]["foreignFlags"]
    check("foreign flag in control.foreignFlags",
          any(f["submittedByTeamId"] == team_b_id and f["ownerTeamId"] == team_a_id and f["labSlug"] == lab for f in foreign))

    # 10. Network isolation of lab containers.
    if args.no_docker:
        skip("network isolation", "--no-docker")
    else:
        isolation_checks(lab, team_a_id, team_b_id, inst_b["port"])

    # 10b. Facilitator mutations that are safe to undo (settings are restored).
    r = team_a.gql_raw("query { control { event { state } } }").json()
    check("control is null for a team (no GraphQL error)", r.get("data", {}).get("control", 0) is None and not r.get("errors"))
    r = team_a.gql(M_SET_LIFETIME, {"m": 15})["setDefaultLifetime"]
    check("setDefaultLifetime refused for a team", r["ok"] is False and r["error"] == "not_staff", str(r.get("error")))
    ctl = staff.gql(Q_CONTROL)["control"]
    check("control lists the smoke teams and B's instance",
          {team_a_id, team_b_id} <= {t["id"] for t in ctl["teams"]}
          and any(i["teamId"] == team_b_id and i["labSlug"] == lab for i in ctl["instances"]))
    r = staff.gql(M_SET_LIFETIME, {"m": ctl["defaultLifetimeMinutes"]})["setDefaultLifetime"]
    check("setDefaultLifetime (unchanged value)", r["ok"], str(r.get("error")))
    toggled = next(item for item in ctl["labs"] if item["slug"] == LIMIT_LABS[2])
    r = staff.gql(M_LAB_ENABLED, {"s": toggled["slug"], "e": not toggled["enabled"]})["setLabEnabled"]
    visible = toggled["slug"] in {item["slug"] for item in team_a.gql(Q_LABS)["labs"]}
    staff.gql(M_LAB_ENABLED, {"s": toggled["slug"], "e": toggled["enabled"]})
    restored = toggled["slug"] in {item["slug"] for item in team_a.gql(Q_LABS)["labs"]}
    check(f"setLabEnabled hides/shows {toggled['slug']} for teams", r["ok"] and visible != toggled["enabled"] and restored == toggled["enabled"])
    shown = next(item for item in ctl["labs"] if item["slug"] == lab)
    r = staff.gql(M_REVEAL, {"s": lab, "r": True})["setSolutionRevealed"]
    solution = team_a.gql(Q_LAB, {"slug": lab})["lab"]["solution"]
    staff.gql(M_REVEAL, {"s": lab, "r": shown["solutionRevealed"]})
    check("setSolutionRevealed shows the solution to teams", r["ok"] and bool(solution))
    r = staff.gql(M_STOP_TEAM, {"l": lab, "t": team_b_id})["stopTeamInstance"]
    state_b = team_b.gql(Q_LAB, {"slug": lab})["lab"]["instance"]["state"]
    check("stopTeamInstance stops team B's instance", r["ok"] and state_b == "STOPPED", f"{r.get('error')} {state_b}")

    # 11. Extend, restart, stop, instance limit.
    before = team_a.gql(Q_LAB, {"slug": lab})["lab"]["instance"]["remainingSeconds"]
    r = instance_call(team_a, "extendInstance", lab)
    after = (r.get("instance") or {}).get("remainingSeconds") or 0
    check("extendInstance adds 10 minutes", r["ok"] and 590 <= after - before <= 610, f"{before}s -> {after}s")
    # The session's limit (Control, "Instances per team", 1 by default): fill it up, then one
    # more start must be refused. The lab itself already counts as one.
    limit = staff.gql("query { control { maxInstances } }")["control"]["maxInstances"]
    extra = LIMIT_LABS[: limit - 1]
    if limit - 1 >= len(LIMIT_LABS):
        skip("instance limit", f"limit {limit} needs more spare labs than the script has")
    else:
        for index, other in enumerate(extra, start=2):
            r = instance_call(team_a, "startInstance", other)
            check(f"startInstance {other} (instance {index} of {limit})", r["ok"], str(r.get("error")))
        r = instance_call(team_a, "startInstance", LIMIT_LABS[len(extra)])
        check(f"one instance more than the limit of {limit} is refused with instance_limit",
              r["ok"] is False and r["error"] == "instance_limit", str(r.get("error")))
        for other in extra:
            r = instance_call(team_a, "stopInstance", other)
            check(f"stopInstance {other}", r["ok"], str(r.get("error")))
    r = instance_call(team_a, "restartInstance", lab)
    inst = r.get("instance") or {}
    check("restartInstance returns a running instance", r["ok"] and inst.get("state") == "RUNNING", str(r.get("error")))
    if inst.get("url"):
        status, _ = wait_reachable(inst["url"] + "/")
        check("restarted instance reachable", status == 200, f"{inst['url']} -> {status}")
        check("restart keeps the flag", run_solve(lab, inst["url"]).get(stage_spec["key"]) == flag_a)
    r = instance_call(team_a, "stopInstance", lab)
    check("stopInstance", r["ok"] and (r.get("instance") or {}).get("state", "STOPPED") == "STOPPED", str(r))
    resp = Browser(inst.get("url") or url).get("/")
    check("stopped instance no longer served", resp.status == 502, f"HTTP {resp.status}")

    # 12. Leaderboard and expected score (labs.md scoring rules).
    board = team_a.gql(Q_LEADERBOARD)["leaderboard"]
    event = team_a.gql(Q_VIEWER)["event"]
    stage_row = next(s for lb in board["labs"] if lb["slug"] == lab for s in lb["stages"] if s["key"] == stage_spec["key"])
    teams_count = event["registeredTeams"]
    # A stage totals 100, 300 or 500 by difficulty: questions 10 each, each fix a fifth of
    # the total, the flag is the rest (fixed).
    total = {"easy": 100, "medium": 300, "hard": 500, "insane": 700}.get(spec.get("difficulty"), 500)
    fix_each = total // 5
    value = max(10, total - 10 * len(stage_spec.get("questions", [])) - fix_each * fix_count)
    expected = 10 * len(stage_spec.get("questions", [])) + value + fix_each * fix_count - 10
    row = next((x for x in board["rows"] if x["teamId"] == team_a_id), None)
    check("leaderboard stage value is the stage total minus the questions and fixes", stage_row["value"] == value,
          f"solves {stage_row['solves']}, teams {teams_count}: expected {value}, got {stage_row['value']}")
    check("leaderboard shows team A with the expected score", row is not None and row["score"] == expected,
          f"expected {expected} (= {len(stage_spec.get('questions', []))}x10 + {value} + {fix_count}x{fix_each} - 10), got {row and row['score']}")
    me = team_a.gql(Q_VIEWER)["viewer"]["team"]
    check("viewer.team.score matches the leaderboard", row is not None and me["score"] == row["score"])


def isolation_checks(lab: str, team_a_id: int, team_b_id: int, port_b: int) -> None:
    try:
        a = app_container(lab, team_a_id)
        b = app_container(lab, team_b_id)
    except (RuntimeError, subprocess.CalledProcessError, FileNotFoundError) as exc:
        check("network isolation", False, f"cannot inspect containers: {exc}")
        return
    b_ip = next(iter(container_ips(b).values()))
    gw = container_ips("ctf-gateway")
    gw_on_a = gw.get(f"ctf-team-{team_a_id}")
    targets = [("team B app by IP", b_ip, 8000), ("team B app by alias", f"p{port_b}", 8000),
               ("backend by name", "backend", 8000), ("spawner by name", "spawner", 9000),
               ("internet 1.1.1.1:443", "1.1.1.1", 443), ("internet 8.8.8.8:53", "8.8.8.8", 53)]
    for name in ("ctf-backend", "ctf-spawner", "ctf-web"):
        for net, ip in container_ips(name).items():
            targets.append((f"{name} on {net}", ip, 8000 if name == "ctf-backend" else 9000 if name == "ctf-spawner" else 8080))
    # The host: Docker bridge gateways and the host's own addresses.
    host_ips = set()
    for net in json.loads(docker("network", "inspect", "bridge", "ctf_edge", "ctf_gateway")):
        for cfg in net["IPAM"]["Config"]:
            if cfg.get("Gateway"):
                host_ips.add(cfg["Gateway"])
    try:
        host_ips.update(ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127."))
    except OSError:
        pass
    host_ips.update(subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split())
    for ip in sorted(h for h in host_ips if ":" not in h):
        targets.append((f"host {ip}:8080", ip, 8080))
        targets.append((f"host {ip}:{port_b}", ip, port_b))
    results = probe_from(a, targets)
    reached = [name for name, outcome in results.items() if outcome == "connected"]
    check("lab container cannot reach team B, backend, spawner, web, host or internet", not reached,
          "reached: " + ", ".join(reached) if reached else
          f"{len(results)} targets unreachable ("
          + ", ".join(f"{k} x{v}" for k, v in sorted(Counter(results.values()).items())) + ")")
    for name, outcome in sorted(results.items()):
        print(f"    {name}: {outcome}")
    if gw_on_a:
        status = http_from(a, f"http://{gw_on_a}:{port_b}/")
        check("gateway refuses requests from lab containers", status == "403", f"HTTP {status}")
    own = http_from(a, "http://127.0.0.1:8000/healthz")
    check("probe sanity: lab reaches itself", own == "200", own)


def cleanup(args, staff: Platform, teams: list, initial_state: str | None) -> None:
    if args.keep:
        print("--keep: leaving smoke teams and instances in place")
        return
    for _client, team_id in teams:
        try:
            r = staff.gql(M_DELETE, {"id": team_id})["deleteTeam"]
            check(f"cleanup: deleteTeam {team_id}", r["ok"], str(r.get("error")))
        except Exception as exc:  # noqa: BLE001
            check(f"cleanup: deleteTeam {team_id}", False, str(exc))
    if initial_state == "PENDING":
        try:
            r = staff.gql(M_EVENT, {"a": "RESET"})["eventAction"]
            check("cleanup: event back to PENDING", r["ok"], str(r.get("error")))
        except Exception as exc:  # noqa: BLE001
            check("cleanup: event back to PENDING", False, str(exc))


if __name__ == "__main__":
    sys.exit(main())
