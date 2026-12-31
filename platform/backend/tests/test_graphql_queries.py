"""Queries: visibility rules, per-team data, cross-team isolation and query counts."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ctf.models import Lab
from ctf.services import event as event_service
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db

LAB = """query($slug: String!) { lab(slug: $slug) {
  slug title format enabled lifetimeMinutes description solution teamPoints tasksDone tasksTotal
  sourceFiles { path content language }
  instance { state url port expiresAt remainingSeconds }
  stages { key title value solves flagCaptured hintTaken hint hintCost
    tasks { id kind prompt formatHint points done locked canAttempt cooldownSeconds explanation
      options { id diff why correct chosen } } } } }"""


def guided(browser) -> dict:
    return browser(LAB, {"slug": "guided-demo"})["lab"]


def tasks_by_kind(lab: dict) -> dict:
    return {t["kind"] + (t["id"] if t["kind"] == "QUESTION" else ""): t for t in lab["stages"][0]["tasks"]}


def fix_of(lab: dict) -> dict:
    return next(t for t in lab["stages"][0]["tasks"] if t["kind"] == "FIX")


def submit(browser, task_id, answer):
    return browser(
        "mutation($t: ID!, $a: String!) { submitAnswer(taskId: $t, answer: $a) { ok error correct pointsAwarded } }",
        {"t": str(task_id), "a": answer},
    )["submitAnswer"]


def capture(browser, slug="guided-demo", stage="main"):
    return submit(browser, task(slug, stage, "flag").id, flag_of(browser.team["id"], slug, stage))


def solve_everything(browser, slug="guided-demo"):
    """Finish every task of the guided demo lab for the browser's team: questions, flag, fix."""
    from ctf.models import Team
    from ctf.services import submissions

    team = Team.objects.get(pk=browser.team["id"])
    for key, value in (("q1", "price"), ("q2", "checkout"), ("q3", "400")):
        assert submissions.submit_answer(team, task(slug, "main", key).id, value).correct
    assert submissions.submit_answer(team, task(slug, "main", "flag").id, flag_of(team.id, slug)).correct
    fix = task(slug, "main", "fix1")
    assert submissions.submit_fix(team, fix.id, fix.options.get(correct=True).id).correct


# ---- viewer and event ----


def test_viewer_anonymous(api):
    assert api("{ viewer { isStaff team { id } } }") == {"viewer": {"isStaff": False, "team": None}}


def test_viewer_team(team_api):
    data = team_api("{ viewer { isStaff team { id name joinCode score rank } } }")
    assert data["viewer"]["team"] == {
        "id": team_api.team["id"],
        "name": "Alpha",
        "joinCode": team_api.team["joinCode"],
        "score": 0,
        "rank": 1,
    }


def test_viewer_staff(staff_api):
    assert staff_api("{ viewer { isStaff team { id } } }")["viewer"] == {"isStaff": True, "team": None}


def test_inactive_staff_is_not_staff(staff_api, django_user_model):
    django_user_model.objects.filter(username="facilitator").update(is_active=False)
    assert staff_api("{ viewer { isStaff } }")["viewer"]["isStaff"] is False


def test_non_staff_user_is_not_staff(api, django_user_model):
    user = django_user_model.objects.create_user("someone", password="x")
    api.client.force_login(user)
    assert api("{ viewer { isStaff } control { defaultLifetimeMinutes } }") == {
        "viewer": {"isStaff": False},
        "control": None,
    }


def test_event_pending(api):
    data = api("{ event { state endsAt remainingSeconds frozen registeredTeams } }")
    assert data["event"] == {
        "state": "PENDING",
        "endsAt": None,
        "remainingSeconds": None,
        "frozen": False,
        "registeredTeams": 0,
    }


def test_event_running_and_paused(team_api, running, clock):
    data = team_api("{ event { state endsAt remainingSeconds frozen registeredTeams } }")["event"]
    assert data["state"] == "RUNNING"
    assert data["endsAt"].startswith("2026-11-12T11:00:00")
    assert data["remainingSeconds"] == 3600
    assert data["registeredTeams"] == 1
    clock.advance(600)
    event_service.pause_event()
    data = team_api("{ event { state endsAt remainingSeconds } }")["event"]
    assert data == {"state": "PAUSED", "endsAt": None, "remainingSeconds": 3000}


def test_event_ended_is_frozen(team_api, running):
    event_service.end_event()
    assert team_api("{ event { state frozen remainingSeconds } }")["event"] == {
        "state": "ENDED",
        "frozen": True,
        "remainingSeconds": 0,
    }


# ---- lab visibility ----


def test_labs_hidden_before_start(team_api, api):
    assert team_api("{ labs { slug } }") == {"labs": []}
    assert api("{ labs { slug } }") == {"labs": []}
    assert team_api('{ lab(slug: "guided-demo") { slug } }') == {"lab": None}


def test_staff_sees_labs_before_start(staff_api, labs):
    assert [lab["slug"] for lab in staff_api("{ labs { slug } }")["labs"]] == ["guided-demo", "chained-demo"]


def test_labs_ordered_by_number_once_running(team_api, running):
    assert [lab["slug"] for lab in team_api("{ labs { slug number } }")["labs"]] == ["guided-demo", "chained-demo"]


def test_disabled_lab_hidden_from_teams_not_staff(team_api, staff_api, running):
    Lab.objects.filter(slug="chained-demo").update(enabled=False)
    assert [lab["slug"] for lab in team_api("{ labs { slug } }")["labs"]] == ["guided-demo"]
    assert team_api('{ lab(slug: "chained-demo") { slug } }') == {"lab": None}
    assert staff_api('{ lab(slug: "chained-demo") { slug enabled } }') == {
        "lab": {"slug": "chained-demo", "enabled": False}
    }


def test_missing_lab_hidden_from_everybody(team_api, staff_api, running):
    Lab.objects.filter(slug="chained-demo").update(present=False)
    assert team_api('{ lab(slug: "chained-demo") { slug } }') == {"lab": None}
    assert staff_api('{ lab(slug: "chained-demo") { slug } }') == {"lab": None}


def test_unknown_and_hostile_slugs(team_api, running):
    for slug in ["nope", "../etc", "guided-demo' OR 1=1 --", "x" * 5000]:
        assert team_api("query($s: String!) { lab(slug: $s) { slug } }", {"s": slug}) == {"lab": None}


def test_anonymous_sees_labs_when_running_but_no_team_data(api, labs, running):
    lab = guided(api)
    assert lab["teamPoints"] == 0
    assert lab["instance"] == {
        "state": "STOPPED",
        "url": None,
        "port": None,
        "expiresAt": None,
        "remainingSeconds": None,
    }
    assert all(not t["canAttempt"] for t in lab["stages"][0]["tasks"])
    assert fix_of(lab)["options"] is None


# ---- lab content ----


def test_lab_fields(team_api, running):
    lab = guided(team_api)
    assert lab["format"] == "GUIDED"
    assert lab["lifetimeMinutes"] == 15
    assert lab["solution"] is None
    assert lab["tasksTotal"] == 5
    assert [f["path"] for f in lab["sourceFiles"]] == ["shop/views.py", "shop/templates/shop/index.html"]
    stage = lab["stages"][0]
    assert stage["value"] == 50  # easy: 100 - 3 questions * 10 - 1 fix * 20
    assert stage["hint"] is None
    assert stage["hintCost"] == 10
    kinds = [t["kind"] for t in stage["tasks"]]
    assert kinds == ["QUESTION", "QUESTION", "QUESTION", "FLAG", "FIX"]
    assert [t["points"] for t in stage["tasks"]] == [10, 10, 10, 50, 20]
    flag = stage["tasks"][3]
    assert flag["prompt"] == "" and flag["formatHint"] is None  # the frontend supplies the text
    assert stage["tasks"][0]["prompt"] == "Which form field does the server read the price from?"
    fix = fix_of(lab)
    assert fix["locked"] is True
    assert fix["options"] is None
    assert fix["explanation"] is None


def test_lifetime_falls_back_to_event_default(team_api, running):
    Lab.objects.filter(slug="guided-demo").update(lifetime_minutes=None)
    event_service.set_default_lifetime(25)
    assert guided(team_api)["lifetimeMinutes"] == 25


def test_chained_lab(team_api, running):
    lab = team_api(LAB, {"slug": "chained-demo"})["lab"]
    assert lab["format"] == "CHAINED"
    assert [s["key"] for s in lab["stages"]] == ["log", "idor", "admin"]
    assert [t["kind"] for t in lab["stages"][0]["tasks"]] == ["FLAG", "FIX"]


def test_solution_hidden_until_revealed(team_api, staff_api, running):
    assert guided(team_api)["solution"] is None
    assert guided(staff_api)["solution"] == "Set the price to 0."
    Lab.objects.filter(slug="guided-demo").update(solution_revealed=True)
    assert guided(team_api)["solution"] == "Set the price to 0."


def test_hint_shown_after_taking_it(team_api, running):
    data = team_api('mutation { takeHint(labSlug: "guided-demo", stageKey: "main") { ok hint } }')
    assert data["takeHint"] == {"ok": True, "hint": "Look at the hidden fields."}
    stage = guided(team_api)["stages"][0]
    assert stage["hintTaken"] is True
    assert stage["hint"] == "Look at the hidden fields."
    assert guided(team_api)["teamPoints"] == -10


def test_fix_options_unlock_after_flag_and_reveal_after_answer(team_api, running):
    assert capture(team_api)["correct"] is True
    fix = fix_of(guided(team_api))
    assert fix["locked"] is False and fix["canAttempt"] is True
    assert len(fix["options"]) == 4
    assert all(o["why"] is None and o["correct"] is None and o["chosen"] is False for o in fix["options"])
    assert fix["explanation"] is None
    wrong = fix["options"][0]
    data = team_api(
        "mutation($t: ID!, $o: ID!) { submitFix(taskId: $t, optionId: $o) { ok correct lab { stages { tasks { kind "
        "explanation canAttempt options { id why correct chosen } } } } } }",
        {"t": fix["id"], "o": wrong["id"]},
    )["submitFix"]
    assert data["ok"] is True
    fix_after = next(t for t in data["lab"]["stages"][0]["tasks"] if t["kind"] == "FIX")
    assert fix_after["canAttempt"] is False
    assert fix_after["explanation"]
    assert all(o["why"] is not None and o["correct"] is not None for o in fix_after["options"])
    assert [o["chosen"] for o in fix_after["options"]].count(True) == 1
    assert sum(o["correct"] for o in fix_after["options"]) == 1


def test_staff_sees_options_and_explanations(staff_api, labs, running):
    fix = fix_of(guided(staff_api))
    assert len(fix["options"]) == 4
    assert all(o["why"] is not None for o in fix["options"])
    assert fix["explanation"]
    assert guided(staff_api)["stages"][0]["hint"] == "Look at the hidden fields."


def test_progress_and_task_state(team_api, running):
    q1 = task("guided-demo", "main", "q1")
    assert submit(team_api, q1.id, "price") == {"ok": True, "error": None, "correct": True, "pointsAwarded": 10}
    capture(team_api)
    lab = guided(team_api)
    assert lab["teamPoints"] == 60  # 10 + the flag (50)
    assert lab["tasksDone"] == 2
    assert lab["stages"][0]["flagCaptured"] is True
    # The flag alone is not a solve: the questions and the fix are still open.
    assert lab["stages"][0]["solves"] == 0
    done = {t["id"]: t["done"] for t in lab["stages"][0]["tasks"]}
    assert done[str(q1.id)] is True


def test_cooldown_shown_after_five_wrong_flags(team_api, running):
    flag = task("guided-demo", "main", "flag")
    for i in range(5):
        assert submit(team_api, flag.id, f"wrong{i}")["correct"] is False
    t = next(t for t in guided(team_api)["stages"][0]["tasks"] if t["id"] == str(flag.id))
    assert t["cooldownSeconds"] == 30
    assert t["canAttempt"] is False


def test_attempts_left_counts_down_and_closes_the_question(team_api, other_api, running):
    q2 = task("guided-demo", "main", "q2")
    query = '{ lab(slug: "guided-demo") { stages { tasks { id kind attemptsLeft canAttempt done } } } }'

    def mine(api):
        return next(t for t in api(query)["lab"]["stages"][0]["tasks"] if t["id"] == str(q2.id))

    assert mine(team_api)["attemptsLeft"] == 3
    for left in (2, 1, 0):
        assert submit(team_api, q2.id, "nope")["correct"] is False
        assert mine(team_api)["attemptsLeft"] == left
    closed = mine(team_api)
    assert closed["canAttempt"] is False and closed["done"] is False
    assert submit(team_api, q2.id, "checkout")["error"] == "no_attempts_left"
    # Another team still has its three attempts; flags and fixes have no counter.
    assert mine(other_api)["attemptsLeft"] == 3
    kinds = {t["kind"]: t["attemptsLeft"] for t in team_api(query)["lab"]["stages"][0]["tasks"]}
    assert kinds["FLAG"] is None and kinds["FIX"] is None


def test_task_never_exposes_answers(team_api, staff_api, labs, running):
    for browser in (team_api, staff_api):
        lab = guided(browser)
        for t in lab["stages"][0]["tasks"]:
            assert set(t) == {
                "id", "kind", "prompt", "formatHint", "points", "done", "locked", "canAttempt",
                "cooldownSeconds", "explanation", "options",
            }  # fmt: skip
            assert "price" not in (t["formatHint"] or "") and "price" not in t["prompt"].split()[-1:]


# ---- cross-team isolation ----


def test_join_code_only_for_own_team(team_api, other_api, running):
    board = other_api("{ viewer { team { id joinCode } } }")["viewer"]["team"]
    assert board["joinCode"] == other_api.team["joinCode"]
    assert board["joinCode"] != team_api.team["joinCode"]


def test_other_team_progress_is_not_visible(team_api, other_api, running):
    capture(team_api)
    team_api('mutation { takeHint(labSlug: "guided-demo", stageKey: "main") { ok } }')
    mine = guided(team_api)
    theirs = guided(other_api)
    assert mine["stages"][0]["flagCaptured"] is True
    assert theirs["stages"][0]["flagCaptured"] is False
    assert theirs["stages"][0]["hint"] is None
    assert theirs["teamPoints"] == 0
    assert fix_of(theirs)["options"] is None
    # The flag alone is not a solve, for either team.
    assert theirs["stages"][0]["solves"] == 0


def test_chosen_option_is_per_team(team_api, other_api, running):
    capture(team_api)
    capture(other_api)
    fix = fix_of(guided(team_api))
    team_api(
        "mutation($t: ID!, $o: ID!) { submitFix(taskId: $t, optionId: $o) { ok } }",
        {"t": fix["id"], "o": fix["options"][0]["id"]},
    )
    theirs = fix_of(guided(other_api))
    assert theirs["canAttempt"] is True
    assert all(o["chosen"] is False and o["why"] is None for o in theirs["options"])


def test_flag_of_another_team_is_rejected(team_api, other_api, running):
    flag = flag_of(team_api.team["id"], "guided-demo")
    result = submit(other_api, task("guided-demo", "main", "flag").id, flag)
    assert result == {"ok": True, "error": None, "correct": False, "pointsAwarded": 0}


def test_deleted_team_session_has_no_team(team_api, running):
    from ctf.models import Team

    Team.objects.filter(pk=team_api.team["id"]).delete()
    assert team_api("{ viewer { team { id } } }") == {"viewer": {"team": None}}


def test_session_with_changed_join_code_has_no_team(team_api, running):
    from ctf.models import Team

    Team.objects.filter(pk=team_api.team["id"]).update(join_code="CHANGED1")
    assert team_api("{ viewer { team { id } } }") == {"viewer": {"team": None}}


# ---- leaderboard ----


def test_leaderboard(team_api, other_api, api, running):
    capture(team_api)
    data = other_api(
        "{ leaderboard { frozen rows { rank teamId teamName score flags fixes hints lastFlagAt isViewer } "
        "labs { slug title stages { key value solves } } } }"
    )["leaderboard"]
    assert data["frozen"] is False
    assert [(r["teamName"], r["rank"], r["isViewer"]) for r in data["rows"]] == [
        ("Alpha", 1, False),
        ("Bravo", 2, True),
    ]
    assert data["rows"][0]["score"] == 50  # fixed: the flag does not decay
    assert data["rows"][0]["lastFlagAt"]
    assert [lab["slug"] for lab in data["labs"]] == ["guided-demo", "chained-demo"]
    anonymous = api("{ leaderboard { rows { isViewer } } }")["leaderboard"]
    assert not any(r["isViewer"] for r in anonymous["rows"])


def test_leaderboard_hides_labs_before_start(team_api, staff_api):
    assert team_api("{ leaderboard { labs { slug } rows { teamName } } }")["leaderboard"] == {
        "labs": [],
        "rows": [{"teamName": "Alpha"}],
    }
    assert len(staff_api("{ leaderboard { labs { slug } } }")["leaderboard"]["labs"]) == 2


def test_leaderboard_frozen_after_end(team_api, running):
    capture(team_api)
    event_service.end_event()
    assert team_api("{ leaderboard { frozen rows { score } } }")["leaderboard"] == {
        "frozen": True,
        "rows": [{"score": 50}],
    }


# ---- query counts ----

LABS_PAGE = """{ viewer { team { id name score rank } } event { state remainingSeconds }
  labs { slug number title category tag difficulty format enabled lifetimeMinutes solution
    teamPoints tasksDone tasksTotal instance { state url port remainingSeconds }
    stages { key title value solves flagCaptured hintTaken hint hintCost
      tasks { id kind prompt formatHint points done locked canAttempt cooldownSeconds explanation
        options { id diff why correct chosen } } } } }"""


def _many_labs(tmp_path, count: int) -> None:
    from ctf.services import labs_loader

    for n in range(1, count + 1):
        folder = tmp_path / f"lab-{n:02d}"
        folder.mkdir()
        (folder / "app.py").write_text("print('hi')\n")
        chained = n > count - 3
        stages = []
        for s in range(3 if chained else 1):
            questions = (
                ""
                if chained
                else "".join(
                    f'\n  [[stages.questions]]\n  prompt = "Q{q}"\n  answer_type = "identifier"\n  answers = ["a{q}"]\n'
                    f'  format_hint = "x"\n'
                    for q in range(3)
                )
            )
            options = "".join(
                f'\n    [[stages.fixes.options]]\n    diff = "d{o}"\n    correct = {"true" if o == 0 else "false"}\n'
                f'    why = "w{o}"\n'
                for o in range(4)
            )
            stages.append(
                f'[[stages]]\nkey = "{"main" if not chained else f"s{s}"}"\ntitle = "Stage {s}"\nhint = "h"\n'
                f'{questions}\n  [[stages.fixes]]\n  prompt = "Fix?"\n  explanation = "e"\n{options}'
            )
        (folder / "lab.toml").write_text(
            f'slug = "lab-{n:02d}"\nnumber = {n}\ntitle = "Lab {n}"\ncategory = "C"\ntag = "T"\n'
            f'difficulty = "easy"\nformat = "{"chained" if chained else "guided"}"\nsession1 = true\n'
            f'lifetime_minutes = 15\ndescription = "D"\nsource = ["app.py"]\nsolution = "S"\n\n' + "\n".join(stages)
        )
    labs_loader.sync_labs(tmp_path)


def test_labs_page_query_count_is_bounded(db, tmp_path, settings, make_api, clock):
    """25 labs and 10 teams with activity: the Labs page costs a fixed number of queries."""
    from ctf.models import Task
    from ctf.services import hints, submissions, teams

    settings.LABS_DIR = tmp_path
    _many_labs(tmp_path, 25)
    Lab.objects.update(enabled=True)
    event_service.start_event(60)
    browsers = []
    for i in range(10):
        browser = make_api()
        browser.team = browser.create_team(f"Team {i}")
        browsers.append(browser)
    team_objs = [teams.get_team(b.team["id"]) for b in browsers]
    flag_tasks = list(Task.objects.filter(kind="flag").select_related("stage__lab"))
    for i, team in enumerate(team_objs):
        for t in flag_tasks[: 5 + i]:
            submissions.submit_answer(team, t.id, flag_of(team.id, t.stage.lab.slug, t.stage.key))
        for t in Task.objects.filter(kind="question")[:10]:
            submissions.submit_answer(team, t.id, "wrong")
        hints.take_hint(team, "lab-01", "main")
    assert Task.objects.count() > 100

    browser = browsers[3]
    browser(LABS_PAGE)  # warm the session and CSRF
    with CaptureQueriesContext(connection) as small:
        browser("{ labs { slug stages { tasks { id done } } } }")
    with CaptureQueriesContext(connection) as full:
        data = browser(LABS_PAGE)
    assert len(data["labs"]) == 25
    print(f"\nLabs page SQL queries (25 labs, 10 teams): full={len(full)} minimal={len(small)}")
    # About 7 of these are the leaderboard behind viewer.team.score/rank; the labs part is ~18.
    assert len(full) <= 35, [q["sql"][:200] for q in full.captured_queries]
    assert len(small) <= 12

    # Fewer labs must not change the count: no per-lab or per-task queries.
    Lab.objects.filter(number__gt=5).update(enabled=False)
    with CaptureQueriesContext(connection) as fewer:
        browser(LABS_PAGE)
    assert len(fewer) == len(full)


# ---- solvers ----


def test_stage_lists_the_teams_that_finished_it_in_order(team_api, other_api, running, clock):
    query = '{ lab(slug: "guided-demo") { stages { solves solvers { teamId teamName solvedAt isViewer } } } }'
    assert team_api(query)["lab"]["stages"][0]["solvers"] == []

    # Capturing the flag is not enough to be listed.
    assert capture(team_api)["correct"] is True
    stage = team_api(query)["lab"]["stages"][0]
    assert stage["solvers"] == [] and stage["solves"] == 0

    # Bravo finishes everything first, then Alpha (which captured its flag earlier).
    clock.advance(60)
    solve_everything(other_api)
    clock.advance(60)
    from ctf.models import Team
    from ctf.services import submissions

    alpha = Team.objects.get(pk=team_api.team["id"])
    for key, value in (("q1", "price"), ("q2", "checkout"), ("q3", "400")):
        submissions.submit_answer(alpha, task("guided-demo", "main", key).id, value)
    fix = task("guided-demo", "main", "fix1")
    submissions.submit_fix(alpha, fix.id, fix.options.get(correct=True).id)

    stage = team_api(query)["lab"]["stages"][0]
    assert stage["solves"] == 2
    assert [(s["teamName"], s["isViewer"]) for s in stage["solvers"]] == [("Bravo", False), ("Alpha", True)]
    assert stage["solvers"][0]["solvedAt"] < stage["solvers"][1]["solvedAt"]
    assert stage["solvers"][0]["teamId"] == other_api.team["id"]

    # The other team sees the same order, with its own row marked.
    seen = other_api(query)["lab"]["stages"][0]["solvers"]
    assert [(s["teamName"], s["isViewer"]) for s in seen] == [("Bravo", True), ("Alpha", False)]


def test_solvers_stop_at_the_end_of_the_session(team_api, other_api, running, clock):
    solve_everything(team_api)
    event_service.end_event()
    query = '{ lab(slug: "guided-demo") { stages { solvers { teamName } } } }'
    assert other_api(query)["lab"]["stages"][0]["solvers"] == [{"teamName": "Alpha"}]


# ---- hints per task and answer masks ----


def test_task_hints_and_answer_masks(team_api, other_api, running):
    query = '{ lab(slug: "guided-demo") { stages { tasks { id kind answerMask hasHint hintTaken hint hintCost } } } }'
    tasks = team_api(query)["lab"]["stages"][0]["tasks"]
    q1, q2 = tasks[0], tasks[1]
    flag = next(t for t in tasks if t["kind"] == "FLAG")
    fix = next(t for t in tasks if t["kind"] == "FIX")
    assert q1["answerMask"] and set(q1["answerMask"]) == {"*"}
    assert flag["answerMask"] == "FLAG{" + "*" * 32 + "}"
    assert fix["answerMask"] is None
    assert (q1["hasHint"], q2["hasHint"], flag["hasHint"], fix["hasHint"]) == (True, False, True, False)
    assert q1["hint"] is None and q1["hintTaken"] is False and q1["hintCost"] == 5
    assert flag["hintCost"] == 10

    taken = team_api("mutation($t: ID!) { takeTaskHint(taskId: $t) { ok error hint } }", {"t": q1["id"]})
    assert taken["takeTaskHint"] == {"ok": True, "error": None, "hint": "Open the page source and read the form."}
    none = team_api("mutation($t: ID!) { takeTaskHint(taskId: $t) { ok error hint } }", {"t": q2["id"]})
    assert none["takeTaskHint"] == {"ok": False, "error": "no_hint", "hint": None}
    bad = team_api('mutation { takeTaskHint(taskId: "999999") { ok error } }')
    assert bad["takeTaskHint"] == {"ok": False, "error": "unknown_task"}

    after = team_api(query)["lab"]["stages"][0]["tasks"]
    assert after[0]["hintTaken"] is True and after[0]["hint"] == "Open the page source and read the form."
    assert next(t for t in after if t["kind"] == "FLAG")["hintTaken"] is False
    # Another team has not taken it and does not see the text.
    theirs = other_api(query)["lab"]["stages"][0]["tasks"][0]
    assert theirs["hintTaken"] is False and theirs["hint"] is None


# ---- the team's own answers ----


def test_my_answer_shows_what_the_team_typed_once_done(team_api, other_api, running):
    q1 = task("guided-demo", "main", "q1")
    flag = task("guided-demo", "main", "flag")
    query = '{ lab(slug: "guided-demo") { stages { tasks { id kind done myAnswer } } } }'

    def answers(api):
        return {t["id"]: t["myAnswer"] for t in api(query)["lab"]["stages"][0]["tasks"]}

    assert set(answers(team_api).values()) == {None}
    submit(team_api, q1.id, "nope")
    assert answers(team_api)[str(q1.id)] is None  # a wrong answer is not shown as the answer
    submit(team_api, q1.id, "  Price ")
    mine = flag_of(team_api.team["id"], "guided-demo")
    submit(team_api, flag.id, mine)

    seen = answers(team_api)
    assert seen[str(q1.id)] == "Price"  # as typed, trimmed
    assert seen[str(flag.id)] == mine
    # Another team never sees it.
    assert set(answers(other_api).values()) == {None}


# ---- the tag names the bug, so it is hidden until the flag ----


def test_tag_is_hidden_until_the_team_captures_the_flag(team_api, other_api, staff_api, running):
    query = '{ lab(slug: "guided-demo") { tag } labs { slug tag } }'
    before = team_api(query)
    assert before["lab"]["tag"] == ""
    assert all(lab["tag"] == "" for lab in before["labs"])
    real = staff_api(query)["lab"]["tag"]
    assert real  # staff always see it

    capture(team_api)
    after = team_api(query)
    assert after["lab"]["tag"] == real
    assert {lab["slug"]: lab["tag"] for lab in after["labs"]}["chained-demo"] == ""
    # Another team still does not see it.
    assert other_api(query)["lab"]["tag"] == ""


# ---- takeaway ----


def test_takeaway_is_revealed_with_the_solution(team_api, staff_api, running):
    query = '{ lab(slug: "guided-demo") { solution takeaway } }'
    assert team_api(query)["lab"] == {"solution": None, "takeaway": None}
    assert staff_api(query)["lab"]["takeaway"].strip() == "- Never trust what the browser sends."
    staff_api('mutation { setSolutionRevealed(slug: "guided-demo", revealed: true) { ok } }')
    shown = team_api(query)["lab"]
    assert shown["solution"] and shown["takeaway"].strip() == "- Never trust what the browser sends."
    # A lab without one returns null.
    staff_api('mutation { setSolutionRevealed(slug: "chained-demo", revealed: true) { ok } }')
    assert team_api('{ lab(slug: "chained-demo") { takeaway } }')["lab"]["takeaway"] is None


# ---- structured solution ----


def test_solution_sections_are_revealed_with_the_solution(team_api, staff_api, running):
    query = (
        '{ lab(slug: "guided-demo") { solution solutionAnswers { stageTitle prompt answer } '
        "solutionFixes { stageTitle prompt diff why explanation } } }"
    )
    hidden = team_api(query)["lab"]
    assert hidden == {"solution": None, "solutionAnswers": None, "solutionFixes": None}

    staff_api('mutation { setSolutionRevealed(slug: "guided-demo", revealed: true) { ok } }')
    shown = team_api(query)["lab"]
    assert [a["answer"] for a in shown["solutionAnswers"]] == ["price", "checkout", "400"]
    assert shown["solutionAnswers"][0]["prompt"] == "Which form field does the server read the price from?"
    fix = task("guided-demo", "main", "fix1")
    correct = fix.options.get(correct=True)
    assert shown["solutionFixes"] == [
        {
            "stageTitle": fix.stage.title,
            "prompt": fix.prompt,
            "diff": correct.diff,
            "why": correct.why,
            "explanation": fix.explanation,
        }
    ]
    # Still hidden for a lab whose solution is not revealed.
    other = team_api('{ lab(slug: "chained-demo") { solutionAnswers { answer } solutionFixes { diff } } }')["lab"]
    assert other == {"solutionAnswers": None, "solutionFixes": None}


def test_chained_lab_solution_lists_one_fix_per_fix_question_and_no_answers(staff_api, labs):
    data = staff_api('{ lab(slug: "chained-demo") { solutionAnswers { answer } solutionFixes { stageTitle } } }')["lab"]
    assert data["solutionAnswers"] == []
    from ctf.models import Task

    assert len(data["solutionFixes"]) == Task.objects.filter(stage__lab__slug="chained-demo", kind="fix").count()


def test_a_chain_stage_is_solved_by_capturing_its_flag(team_api, other_api, running):
    query = '{ lab(slug: "chained-demo") { stages { key solves solvers { teamName } } } }'
    assert capture(team_api, "chained-demo", "log")["correct"] is True
    stages = {s["key"]: s for s in other_api(query)["lab"]["stages"]}
    # The flag is enough in a chain, even with the stage's fix question unanswered.
    assert stages["log"]["solvers"] == [{"teamName": "Alpha"}] and stages["log"]["solves"] == 1
    assert stages["idor"]["solvers"] == [] and stages["idor"]["solves"] == 0


def test_lab_solvers_lists_teams_that_solved_the_whole_lab(team_api, other_api, running, clock):
    chain = '{ lab(slug: "chained-demo") { solvers { teamName solvedAt isViewer } stages { key } } }'
    keys = [s["key"] for s in team_api(chain)["lab"]["stages"]]
    assert team_api(chain)["lab"]["solvers"] == []

    # Alpha captures every flag but the last: not a solver of the lab yet.
    for key in keys[:-1]:
        clock.advance(10)
        assert capture(team_api, "chained-demo", key)["correct"] is True
    assert team_api(chain)["lab"]["solvers"] == []

    # Bravo captures them all first, then Alpha its last one.
    for key in keys:
        clock.advance(10)
        assert capture(other_api, "chained-demo", key)["correct"] is True
    clock.advance(10)
    assert capture(team_api, "chained-demo", keys[-1])["correct"] is True

    solvers = team_api(chain)["lab"]["solvers"]
    assert [(s["teamName"], s["isViewer"]) for s in solvers] == [("Bravo", False), ("Alpha", True)]
    assert solvers[0]["solvedAt"] < solvers[1]["solvedAt"]

    # A guided lab: the teams that finished every task.
    guided_query = '{ lab(slug: "guided-demo") { solvers { teamName } } }'
    capture(team_api)
    assert team_api(guided_query)["lab"]["solvers"] == []
    solve_everything(other_api)
    assert team_api(guided_query)["lab"]["solvers"] == [{"teamName": "Bravo"}]
