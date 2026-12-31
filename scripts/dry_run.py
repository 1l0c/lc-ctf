#!/usr/bin/env python3
"""Facilitator's pre-session dry run: solve every enabled lab through the real platform.

    docker compose up -d --wait
    python3 scripts/dry_run.py [--base http://127.0.0.1:8080] [--labs price-tag,notes]
                               [--keep-session] [--reset]

Standard library only. It logs in as the facilitator (`admin`, password from .env), starts the
session if it is not running, creates two test teams and, for every enabled lab (or the labs
given with --labs):

  team A: start an instance, wait until the gateway serves it, run labs/<slug>/solve.py
          against the instance URL, submit the flag(s), answer every guiding question with
          the first accepted answer from lab.toml, answer each fix question with the correct
          option (found by matching the diff text from lab.toml, since option ids are shuffled
          per team), check the points awarded, stop the instance;
  team B: does the same for every second lab (so stage values decay for the labs both teams
          solve and stay higher for the others), and takes one hint.

Instances are started one at a time per team, so a team never holds more than 2 of its
3 allowed instances. Right after team A's first capture, team B submits that flag and it must be refused.
Then it checks the leaderboard against scores computed here from the scoring rules, and cleans up: both teams
are deleted (which also stops anything left running) and the session is put back in the
state it was found in (a session that was not started is reset to "not started"; pass
--keep-session to leave it running). A PAUSED or ENDED session is refused unless --reset is
given, which wipes all results.

Prints PASS/FAIL per lab and a summary; the exit code is 0 only if everything passed.
"""

import argparse
import math
import re
import secrets
import sys
import time
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Fatal, Platform, read_env, run_solve, wait_reachable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FLAG_RE = re.compile(r"FLAG\{[0-9a-f]{32}\}")

Q_VIEWER = "query { viewer { isStaff team { id name score } } event { state registeredTeams remainingSeconds } }"
Q_LABS = "query { labs { slug enabled } }"
INSTANCE = "instance { state url port remainingSeconds }"
Q_LAB = """query($slug: String!) { lab(slug: $slug) { slug teamPoints lifetimeMinutes %s
  stages { key value solves flagCaptured hintTaken
    tasks { id kind prompt points done locked canAttempt options { id diff } } } } }""" % INSTANCE
Q_CONTROL = "query { control { labs { slug enabled } instances { labSlug teamId } } }"
Q_LEADERBOARD = """query { leaderboard { frozen rows { teamId score flags fixes hints }
  labs { slug stages { key value solves } } } }"""
M_EVENT = "mutation($a: EventAction!, $d: Int) { eventAction(action: $a, durationMinutes: $d) { ok error message event { state } } }"
M_CREATE = "mutation($n: String!) { createTeam(name: $n) { ok error message team { id } } }"
M_DELETE = "mutation($id: Int!) { deleteTeam(teamId: $id) { ok error message } }"
M_ANSWER = "mutation($t: ID!, $a: String!) { submitAnswer(taskId: $t, answer: $a) { ok error message correct pointsAwarded } }"
M_FIX = "mutation($t: ID!, $o: ID!) { submitFix(taskId: $t, optionId: $o) { ok error message correct pointsAwarded } }"
M_HINT = "mutation($l: String!, $s: String!) { takeHint(labSlug: $l, stageKey: $s) { ok error message hint } }"
M_INST = "mutation($l: String!) { %s(labSlug: $l) { ok error message " + INSTANCE + " } }"



# (slug, stage key) -> value of that stage's flag, filled from lab.toml as labs are solved.
FLAG_VALUES: dict[tuple[str, str], int] = {}


STAGE_TOTALS = {"easy": 100, "medium": 300, "hard": 500, "insane": 700}


def fix_value(difficulty: str) -> int:
    """A correct fix is worth a fifth of its stage's total."""
    return STAGE_TOTALS.get(difficulty, 500) // 5


def flag_value(stage_spec: dict, difficulty: str) -> int:
    """labs.md, "Rules": a stage totals 100, 300, 500 or 700 by difficulty; questions 10 each,
    each fix a fifth of the total, the flag the rest."""
    total = STAGE_TOTALS.get(difficulty, 500)
    fixes = len(stage_spec.get("fixes", []))
    return max(10, total - 10 * len(stage_spec.get("questions", [])) - fix_value(difficulty) * fixes)


def stage_value(key: tuple[str, str]) -> int:
    """Fixed value of a stage's flag (it does not change with the number of solves)."""
    return FLAG_VALUES[key]


class LabRun:
    """Checks for one lab: every failed check is kept with its detail."""

    def __init__(self, slug: str):
        self.slug = slug
        self.failures: list[str] = []
        self.checks = 0
        self.notes: list[str] = []

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        self.checks += 1
        if not ok:
            self.failures.append(label + (f" ({detail})" if detail else ""))
        return ok


def instance_call(team: Platform, op: str, lab: str) -> dict:
    """start/extend/restart/stopInstance, waiting out the 10-second restart cooldown."""
    deadline = time.time() + 30
    while True:
        result = team.gql(M_INST % op, {"l": lab})[op]
        if result.get("error") == "cooldown" and time.time() < deadline:
            time.sleep(2)
            continue
        return result


def running_instances(staff: Platform, team_id: int) -> list[str]:
    return [i["labSlug"] for i in staff.gql(Q_CONTROL)["control"]["instances"] if i["teamId"] == team_id]


def solve_lab(run: LabRun, staff: Platform, team: Platform, team_id: int, spec: dict,
              take_hint: bool, ledger: dict) -> dict:
    """Start, solve, answer and stop one lab for one team. Returns the flags it captured."""
    slug = run.slug
    held = running_instances(staff, team_id)
    limit = staff.gql("query { control { maxInstances } }")["control"]["maxInstances"]
    run.check(len(held) < limit, f"team holds fewer than its limit of {limit} instance(s) before start", ", ".join(held))

    t0 = time.time()
    r = instance_call(team, "startInstance", slug)
    inst = r.get("instance") or {}
    if not run.check(r["ok"] and inst.get("state") == "RUNNING", "startInstance", f"{r.get('error')}: {r.get('message')}"):
        return {}
    lifetime = spec.get("lifetime_minutes", 15) * 60
    run.check(lifetime - 30 <= (inst.get("remainingSeconds") or 0) <= lifetime,
              "instance lifetime matches lab.toml", f"{inst.get('remainingSeconds')} s, lab.toml {lifetime} s")
    url = inst["url"]
    status, _ = wait_reachable(url + "/", timeout=30)
    if not run.check(status == 200, "lab reachable through the gateway", f"{url}/ -> HTTP {status}"):
        instance_call(team, "stopInstance", slug)
        return {}
    run.notes.append(f"start {time.time() - t0:.1f}s")

    flags = {}
    try:
        flags = run_solve(slug, url)
    except Exception as exc:  # noqa: BLE001 - reported as a failed check
        run.check(False, "solve.py", str(exc))
    stage_keys = [s["key"] for s in spec["stages"]]
    run.check(set(flags) == set(stage_keys) and all(FLAG_RE.fullmatch(v or "") for v in flags.values()),
              "solve.py prints one flag per stage", str(flags))

    page = team.gql(Q_LAB, {"slug": slug})["lab"]
    for stage_spec, stage in zip(spec["stages"], page["stages"], strict=True):
        key = stage["key"]
        run.check(key == stage_spec["key"], "stage order matches lab.toml", f"{key} != {stage_spec['key']}")
        difficulty = spec.get("difficulty", "hard")
        FLAG_VALUES[(slug, key)] = flag_value(stage_spec, difficulty)
        tasks = stage["tasks"]
        questions = [t for t in tasks if t["kind"] == "QUESTION"]
        flag_task = next(t for t in tasks if t["kind"] == "FLAG")

        # Questions: the first accepted answer from lab.toml, matched by prompt.
        by_prompt = {t["prompt"]: t for t in questions}
        for q in stage_spec.get("questions", []):
            task = by_prompt.get(q["prompt"])
            if not run.check(task is not None, f"question on the page: {q['prompt'][:50]}"):
                continue
            if q["answer_type"] == "regex":
                run.notes.append("regex question skipped")
                continue
            a = team.gql(M_ANSWER, {"t": task["id"], "a": q["answers"][0]})["submitAnswer"]
            if run.check(a["ok"] and a["correct"] is True and a["pointsAwarded"] == 10,
                         f"question accepts {q['answers'][0]!r} for 10 points", str(a)):
                ledger["points"] += 10

        # Hint of the flag: costs 10 and returns lab.toml's text. Taken before the flag, since a
        # finished task no longer offers its hint.
        if take_hint:
            h = team.gql(M_HINT, {"l": slug, "s": key})["takeHint"]
            if run.check(h["ok"] and h["hint"] == stage_spec["hint"], f"takeHint returns the hint ({key})", str(h.get("error"))):
                ledger["hints"] += 1

        # Flag: worth the stage's fixed value.
        flag = flags.get(key, "")
        a = team.gql(M_ANSWER, {"t": flag_task["id"], "a": flag})["submitAnswer"]
        solves_now = ledger["solves"].get((slug, key), 0) + 1
        expected_value = stage_value((slug, key))
        if run.check(a["ok"] and a["correct"] is True, f"flag accepted ({key})", str(a)):
            ledger["solves"][(slug, key)] = solves_now
            ledger["captures"].append((slug, key))
            run.check(a["pointsAwarded"] == expected_value, f"flag points = stage value ({key})",
                      f"expected {expected_value} (solves {solves_now}, teams {ledger['teams']}), got {a['pointsAwarded']}")

        # Fixes: unlocked by the flag; the correct option is found by its diff text.
        page = team.gql(Q_LAB, {"slug": slug})["lab"]
        stage_now = next(s for s in page["stages"] if s["key"] == key)
        fix_tasks = [t for t in stage_now["tasks"] if t["kind"] == "FIX"]
        run.check(len(fix_tasks) == len(stage_spec.get("fixes", [])), "fix questions on the page")
        for fix_spec, task in zip(stage_spec.get("fixes", []), fix_tasks, strict=False):
            correct_diff = next(o["diff"] for o in fix_spec["options"] if o["correct"]).strip()
            run.check(not task["locked"] and task["canAttempt"], "fix question unlocked after the flag")
            option = next((o for o in task["options"] or [] if o["diff"].strip() == correct_diff), None)
            if not run.check(option is not None, "correct fix option found by its diff",
                             f"{len(task['options'] or [])} option(s) on the page"):
                continue
            a = team.gql(M_FIX, {"t": task["id"], "o": option["id"]})["submitFix"]
            if run.check(a["ok"] and a["correct"] is True and a["pointsAwarded"] == fix_value(difficulty),
                         f"correct fix accepted for {fix_value(difficulty)}", str(a)):
                ledger["points"] += fix_value(difficulty)
    page = team.gql(Q_LAB, {"slug": slug})["lab"]
    run.check(all(t["done"] for s in page["stages"] for t in s["tasks"]), "every task of the lab is done")

    r = instance_call(team, "stopInstance", slug)
    run.check(r["ok"] and (r.get("instance") or {}).get("state", "STOPPED") == "STOPPED", "stopInstance", str(r.get("error")))
    run.check(slug not in running_instances(staff, team_id), "instance gone from control.instances")
    return flags


def admin_login(staff: Platform, base: str) -> None:
    password = read_env().get("CTF_ADMIN_PASSWORD")
    if not password:
        raise Fatal("CTF_ADMIN_PASSWORD not found in .env")
    page = staff.get("/admin/login/?next=/admin/")
    match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text)
    if page.status != 200 or not match:
        raise Fatal(f"admin login page: HTTP {page.status}")
    staff.post_form("/admin/login/?next=/admin/", {
        "csrfmiddlewaretoken": match.group(1), "username": "admin", "password": password, "next": "/admin/",
    }, origin=base, referer=f"{base}/admin/login/?next=/admin/")
    if not staff.gql(Q_VIEWER)["viewer"]["isStaff"]:
        raise Fatal("facilitator login failed (wrong password in .env, or locked by django-axes)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8080", help="platform URL")
    parser.add_argument("--labs", default="", help="comma-separated lab slugs (default: every enabled lab)")
    parser.add_argument("--keep-session", action="store_true",
                        help="leave the session running at the end (default: back to the state it was in)")
    parser.add_argument("--reset", action="store_true",
                        help="reset a PAUSED or ENDED session first (wipes all results)")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    started = time.time()

    staff = Platform(base)
    teams: list[int] = []
    runs: list[LabRun] = []
    global_failures: list[str] = []
    initial_state = None
    try:
        admin_login(staff, base)
        viewer = staff.gql(Q_VIEWER)
        initial_state = viewer["event"]["state"]
        print(f"session before the run: {initial_state}, registered teams: {viewer['event']['registeredTeams']}")
        if initial_state in ("PAUSED", "ENDED"):
            if not args.reset:
                raise Fatal(f"the session is {initial_state}; rerun with --reset (wipes all results) or reset it on the Control page")
            r = staff.gql(M_EVENT, {"a": "RESET"})["eventAction"]
            if not r["ok"]:
                raise Fatal(f"reset failed: {r}")
            initial_state = "PENDING"

        enabled = [lab["slug"] for lab in staff.gql(Q_CONTROL)["control"]["labs"] if lab["enabled"]]
        wanted = [s.strip() for s in args.labs.split(",") if s.strip()] or enabled
        for slug in wanted:
            if slug not in enabled:
                raise Fatal(f"lab {slug!r} is not enabled (enable it on the Control page) or does not exist")
        specs = {slug: tomllib.loads((ROOT / "labs" / slug / "lab.toml").read_text()) for slug in wanted}

        # Baseline from real teams already on the leaderboard (a RUNNING session).
        board = staff.gql(Q_LEADERBOARD)["leaderboard"]
        baseline = {(lb["slug"], s["key"]): s["solves"] for lb in board["labs"] for s in lb["stages"]}

        suffix = secrets.token_hex(3)
        clients = []
        for name in ("a", "b"):
            client = Platform(base)
            r = client.gql(M_CREATE, {"n": f"dry-run-{name}-{suffix}"})["createTeam"]
            if not r["ok"]:
                raise Fatal(f"createTeam: {r['error']} {r['message']}")
            teams.append(int(r["team"]["id"]))
            clients.append(client)
        team_a, team_b = clients
        id_a, id_b = teams

        if initial_state == "PENDING":
            r = staff.gql(M_EVENT, {"a": "START", "d": 120})["eventAction"]
            if not r["ok"]:
                raise Fatal(f"session start failed: {r}")
            print("session started for the dry run")
        visible = {lab["slug"] for lab in team_a.gql(Q_LABS)["labs"]}
        missing = [s for s in wanted if s not in visible]
        if missing:
            raise Fatal(f"labs not visible to a team: {', '.join(missing)}")

        n_teams = team_a.gql(Q_VIEWER)["event"]["registeredTeams"]
        ledger_a = {"points": 0, "hints": 0, "captures": [], "teams": n_teams, "solves": dict(baseline)}
        ledger_b = {"points": 0, "hints": 0, "captures": [], "teams": n_teams, "solves": ledger_a["solves"]}
        b_labs = set(wanted[::2])
        hint_lab = wanted[0]
        flags_a: dict[str, dict] = {}
        foreign_checked = False
        print(f"{len(wanted)} lab(s); team A ({id_a}) solves all, team B ({id_b}) solves {', '.join(sorted(b_labs))}\n")

        for slug in wanted:
            run = LabRun(slug)
            runs.append(run)
            t0 = time.time()
            try:
                flags_a[slug] = solve_lab(run, staff, team_a, id_a, specs[slug], False, ledger_a)
                if not foreign_checked and flags_a[slug]:
                    # Before team B solves this lab: team A's flag must be refused for B.
                    foreign_checked = True
                    stage = team_b.gql(Q_LAB, {"slug": slug})["lab"]["stages"][0]
                    flag_task = next(t for t in stage["tasks"] if t["kind"] == "FLAG")
                    r = team_b.gql(M_ANSWER, {"t": flag_task["id"], "a": flags_a[slug][stage["key"]]})["submitAnswer"]
                    run.check(r["ok"] and r["correct"] is False, "team A's flag refused for team B", str(r))
                    run.notes.append("A's flag refused for B" if r["ok"] and r["correct"] is False else "A's flag NOT refused for B")
                if slug in b_labs:
                    solve_lab(run, staff, team_b, id_b, specs[slug], slug == hint_lab, ledger_b)
            except Fatal as exc:
                run.check(False, "GraphQL request", str(exc))
            label = "PASS" if not run.failures else "FAIL"
            who = "A+B" if slug in b_labs else "A"
            print(f"[{label}] {slug:<13} teams {who:<3} {run.checks:>3} checks  {time.time() - t0:5.1f}s"
                  + (f"  ({'; '.join(run.notes)})" if run.notes else ""), flush=True)
            for failure in run.failures:
                print(f"         - {failure}")

        if not foreign_checked:
            global_failures.append("no flag captured, so the cross-team flag check did not run")

        # Leaderboard: values and totals computed here.
        board = staff.gql(Q_LEADERBOARD)["leaderboard"]
        values = {(lb["slug"], s["key"]): s for lb in board["labs"] for s in lb["stages"]}
        for key, solves in ledger_a["solves"].items():
            if key[0] not in wanted:
                continue
            row = values.get(key)
            want = stage_value(key)
            if row is None or row["solves"] != solves or row["value"] != want:
                global_failures.append(f"leaderboard {key[0]}/{key[1]}: expected solves {solves} value {want}, got {row}")
        totals = {}
        for team_id, ledger in ((id_a, ledger_a), (id_b, ledger_b)):
            flag_points = sum(stage_value(k) for k in ledger["captures"])
            totals[team_id] = ledger["points"] + flag_points - 10 * ledger["hints"]
            row = next((r for r in board["rows"] if r["teamId"] == team_id), None)
            label = "A" if team_id == id_a else "B"
            detail = (f"questions+fixes {ledger['points']} + flags {flag_points} - hints {10 * ledger['hints']}"
                      f" = {totals[team_id]}, leaderboard {row and row['score']}")
            if row is None or row["score"] != totals[team_id] or row["flags"] != len(ledger["captures"]) or row["hints"] != ledger["hints"]:
                global_failures.append(f"team {label} score: {detail}")
            else:
                print(f"[PASS] team {label} leaderboard total: {detail}")
    except Fatal as exc:
        global_failures.append(f"stopped: {exc}")
    except Exception as exc:  # noqa: BLE001 - report and clean up
        global_failures.append(f"unexpected error: {type(exc).__name__}: {exc}")
    finally:
        global_failures.extend(cleanup(staff, teams, initial_state, args.keep_session))

    failed_labs = [r for r in runs if r.failures]
    print()
    for failure in global_failures:
        print(f"[FAIL] {failure}")
    print(f"\nSummary: {len(runs) - len(failed_labs)}/{len(runs)} labs passed"
          + (f" (failed: {', '.join(r.slug for r in failed_labs)})" if failed_labs else "")
          + f", {sum(r.checks for r in runs)} lab checks, {len(global_failures)} other failure(s),"
          f" {time.time() - started:.0f} s")
    return 1 if failed_labs or global_failures or not runs else 0


def cleanup(staff: Platform, teams: list[int], initial_state: str | None, keep_session: bool) -> list[str]:
    failures = []
    for team_id in teams:
        try:
            r = staff.gql(M_DELETE, {"id": team_id})["deleteTeam"]
            if not r["ok"]:
                failures.append(f"cleanup: deleteTeam {team_id}: {r['error']}")
        except Exception as exc:  # noqa: BLE001
            failures.append(f"cleanup: deleteTeam {team_id}: {exc}")
    try:
        left = [i for i in staff.gql(Q_CONTROL)["control"]["instances"] if i["teamId"] in teams]
        if left:
            failures.append(f"cleanup: instances still running: {left}")
        if initial_state == "PENDING" and not keep_session:
            r = staff.gql(M_EVENT, {"a": "RESET"})["eventAction"]
            if not r["ok"]:
                failures.append(f"cleanup: reset to PENDING failed: {r['error']}")
            else:
                print("cleanup: test teams deleted, session back to not started")
        else:
            print(f"cleanup: test teams deleted, session left {staff.gql(Q_VIEWER)['event']['state']}")
    except Exception as exc:  # noqa: BLE001
        failures.append(f"cleanup: {exc}")
    return failures


if __name__ == "__main__":
    sys.exit(main())
