"""Mutations: teams, answers, hints, facilitator actions and the authorisation matrix."""

import pytest

from ctf.models import Attempt, Completion, HintTaken, Lab, RateLimitHit, Task, Team
from ctf.services import event as event_service
from ctf.services import teams as team_service
from tests.gql import Api
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db

TEAM_FIELDS = "ok error message team { id name joinCode score rank }"
ANSWER_FIELDS = "ok error message correct pointsAwarded cooldownSeconds lab { slug tasksDone }"


def create(browser, name):
    return browser(f"mutation($n: String!) {{ createTeam(name: $n) {{ {TEAM_FIELDS} }} }}", {"n": name})["createTeam"]


def join(browser, code):
    return browser(f"mutation($c: String!) {{ joinTeam(code: $c) {{ {TEAM_FIELDS} }} }}", {"c": code})["joinTeam"]


def answer(browser, task_id, value):
    return browser(
        f"mutation($t: ID!, $a: String!) {{ submitAnswer(taskId: $t, answer: $a) {{ {ANSWER_FIELDS} }} }}",
        {"t": str(task_id), "a": value},
    )["submitAnswer"]


def fix(browser, task_id, option_id):
    return browser(
        f"mutation($t: ID!, $o: ID!) {{ submitFix(taskId: $t, optionId: $o) {{ {ANSWER_FIELDS} }} }}",
        {"t": str(task_id), "o": str(option_id)},
    )["submitFix"]


def hint(browser, slug="guided-demo", stage="main"):
    return browser(
        "mutation($l: String!, $s: String!) { takeHint(labSlug: $l, stageKey: $s) { ok error message hint } }",
        {"l": slug, "s": stage},
    )["takeHint"]


# ---- teams ----


def test_create_team_logs_the_browser_in(api, labs):
    result = create(api, "  Red   Team ")
    assert result["ok"] is True
    assert result["team"]["name"] == "Red Team"
    assert len(result["team"]["joinCode"]) == 8
    assert api("{ viewer { team { name } } }")["viewer"]["team"]["name"] == "Red Team"


def test_create_team_errors(api, make_api, labs):
    assert create(api, "")["error"] == "bad_name"
    assert create(api, "x" * 41)["error"] == "bad_name"
    assert create(api, "x" * 10_000)["error"] == "bad_name"
    assert create(api, "bad\x00name")["error"] == "bad_name"
    create(api, "Taken")
    other = make_api()
    assert create(other, "TAKEN")["error"] == "name_taken"


def test_create_team_when_already_in_one(team_api):
    assert create(team_api, "Second")["error"] == "already_in_team"
    assert Team.objects.count() == 1


def test_create_team_is_rate_limited_per_session(api, labs, settings):
    settings.CTF_RATE_LIMITS = {**settings.CTF_RATE_LIMITS, "create_session": (2, 3600)}
    for i in range(2):
        assert create(api, f"T{i}")["ok"]
        api("mutation { leaveTeam { ok } }")
    assert create(api, "T9")["error"] == "rate_limited"


def test_create_team_is_rate_limited_per_ip_across_sessions(db, labs, settings):
    settings.CTF_RATE_LIMITS = {**settings.CTF_RATE_LIMITS, "create_ip": (3, 3600)}
    for i in range(3):
        assert create(Api(), f"T{i}")["ok"]
    assert create(Api(), "T9")["error"] == "rate_limited"
    # Another address is not affected.
    assert create(Api(REMOTE_ADDR="10.0.0.2"), "T10")["ok"]


def test_join_team(team_api, make_api):
    other = make_api()
    code = team_api.team["joinCode"]
    result = join(other, f" {code[:4].lower()}-{code[4:]} ")
    assert result["ok"] is True
    assert result["team"]["id"] == team_api.team["id"]
    assert result["team"]["joinCode"] == code
    assert other("{ viewer { team { id } } }")["viewer"]["team"]["id"] == team_api.team["id"]


def test_join_team_errors(team_api, make_api):
    other = make_api()
    assert join(other, "WRONGCOD")["error"] == "bad_code"
    assert join(other, "")["error"] == "bad_code"
    assert join(other, "A" * 100_00)["error"] == "bad_code"
    assert join(team_api, team_api.team["joinCode"])["error"] == "already_in_team"


def test_join_team_rate_limited_per_session(team_api, make_api, settings):
    other = make_api()
    limit = settings.CTF_RATE_LIMITS["join_session"][0]
    for _ in range(limit):
        assert join(other, "WRONGCOD")["error"] == "bad_code"
    result = join(other, team_api.team["joinCode"])
    assert result["error"] == "rate_limited"
    assert result["team"] is None
    assert "wait" in result["message"]


def test_join_team_rate_limited_per_ip_when_cookies_are_dropped(team_api, settings):
    """Throwing the session away does not reset the per-address limit."""
    limit = settings.CTF_RATE_LIMITS["join_ip"][0]
    for _ in range(limit):
        assert join(Api(), "WRONGCOD")["error"] == "bad_code"
    assert join(Api(), team_api.team["joinCode"])["error"] == "rate_limited"
    assert join(Api(REMOTE_ADDR="10.9.9.9"), team_api.team["joinCode"])["ok"] is True


def test_join_rate_limit_uses_forwarded_address_behind_proxy(team_api, settings):
    settings.CTF_PROXY_COUNT = 1
    settings.CTF_RATE_LIMITS = {**settings.CTF_RATE_LIMITS, "join_ip": (2, 600)}
    # The client forges X-Forwarded-For; nginx appends the real address as the last entry.
    for i in range(2):
        assert join(Api(HTTP_X_FORWARDED_FOR=f"1.1.1.{i}, 172.16.0.5"), "WRONGCOD")["error"] == "bad_code"
    assert join(Api(HTTP_X_FORWARDED_FOR="9.9.9.9, 172.16.0.5"), "WRONGCOD")["error"] == "rate_limited"
    assert join(Api(HTTP_X_FORWARDED_FOR="172.16.0.6"), team_api.team["joinCode"])["ok"] is True


def test_join_rate_limit_window_expires(team_api, make_api, settings, clock):
    other = make_api()
    settings.CTF_RATE_LIMITS = {**settings.CTF_RATE_LIMITS, "join_session": (2, 600)}
    join(other, "WRONGCOD")
    join(other, "WRONGCOD")
    assert join(other, team_api.team["joinCode"])["error"] == "rate_limited"
    clock.advance(601)
    assert join(other, team_api.team["joinCode"])["ok"] is True
    assert RateLimitHit.objects.filter(created_at__lte=clock.now).count() <= 4


def test_successful_join_does_not_count(team_api, make_api, settings):
    for _ in range(settings.CTF_RATE_LIMITS["join_session"][0] + 2):
        browser = make_api()
        assert join(browser, team_api.team["joinCode"])["ok"]


def test_join_cycles_the_session_key(team_api, make_api):
    other = make_api()
    other.csrf()
    before = (
        other.client.cookies["ctf_platform_session"].value if "ctf_platform_session" in other.client.cookies else ""
    )
    join(other, team_api.team["joinCode"])
    assert other.client.cookies["ctf_platform_session"].value != before


def test_join_code_strength():
    codes = {team_service.new_join_code() for _ in range(2000)}
    assert len(codes) == 2000
    assert all(len(c) == 8 and set(c) <= set(team_service.CODE_ALPHABET) for c in codes)
    assert len(team_service.CODE_ALPHABET) ** team_service.CODE_LENGTH >= 2**40


def test_leave_team(team_api):
    assert team_api("mutation { leaveTeam { ok error message } }")["leaveTeam"]["ok"] is True
    assert team_api("{ viewer { team { id } } }")["viewer"]["team"] is None
    assert Team.objects.filter(pk=team_api.team["id"]).exists()
    assert team_api("mutation { leaveTeam { ok error } }")["leaveTeam"] == {"ok": False, "error": "no_team"}


def test_leave_team_keeps_a_staff_login(staff_api, labs):
    create(staff_api, "Staff team")
    staff_api("mutation { leaveTeam { ok } }")
    assert staff_api("{ viewer { isStaff team { id } } }")["viewer"] == {"isStaff": True, "team": None}


# ---- answers ----


def test_submit_answer_correct_and_wrong(team_api, running):
    q1 = task("guided-demo", "main", "q1")
    wrong = answer(team_api, q1.id, "nope")
    assert wrong["ok"] is True and wrong["correct"] is False and wrong["error"] is None
    right = answer(team_api, q1.id, "price")
    assert right == {
        "ok": True,
        "error": None,
        "message": "Correct!",
        "correct": True,
        "pointsAwarded": 10,
        "cooldownSeconds": 0,
        "lab": {"slug": "guided-demo", "tasksDone": 1},
    }


def test_submit_answer_errors(team_api, api, running, labs):
    q1, flag, fix_task = (task("guided-demo", "main", k) for k in ("q1", "flag", "fix1"))
    assert answer(api, q1.id, "price")["error"] == "no_team"
    assert answer(team_api, 999999, "x")["error"] == "unknown_task"
    assert answer(team_api, "abc", "x")["error"] == "unknown_task"
    assert answer(team_api, "1" * 50, "x")["error"] == "bad_request"
    assert answer(team_api, q1.id, "x" * 1001)["error"] == "bad_request"
    assert answer(team_api, fix_task.id, "x")["error"] == "bad_request"
    answer(team_api, q1.id, "price")
    assert answer(team_api, q1.id, "price")["error"] == "already_done"
    assert answer(team_api, flag.id, flag_of(team_api.team["id"], "guided-demo"))["correct"] is True


def test_submit_answer_rate_limited(team_api, running):
    flag = task("guided-demo", "main", "flag")
    for i in range(5):
        answer(team_api, flag.id, f"w{i}")
    result = answer(team_api, flag.id, flag_of(team_api.team["id"], "guided-demo"))
    assert result["error"] == "rate_limited"
    assert result["cooldownSeconds"] == 30
    assert not Completion.objects.exists()


def test_question_accepts_three_wrong_answers_then_closes(team_api, running):
    q2 = task("guided-demo", "main", "q2")
    for i in range(3):
        assert answer(team_api, q2.id, f"w{i}")["correct"] is False
    assert answer(team_api, q2.id, "checkout")["error"] == "no_attempts_left"
    assert not Completion.objects.exists()


def test_submit_answer_event_not_running(team_api, labs):
    assert answer(team_api, task("guided-demo", "main", "q1").id, "price")["error"] == "event_not_running"


def test_submit_answer_to_disabled_lab(team_api, running):
    Lab.objects.filter(slug="guided-demo").update(enabled=False)
    result = answer(team_api, task("guided-demo", "main", "q1").id, "price")
    assert result["error"] == "unknown_task"
    assert result["lab"] is None


def test_answer_payload_lab_hidden_when_not_visible(team_api, running, mocker):
    """The payload never returns a lab the viewer may not see."""
    q1 = task("guided-demo", "main", "q1")
    answer(team_api, q1.id, "nope")
    Lab.objects.filter(slug="guided-demo").update(enabled=False)
    mocker.patch(
        "ctf.services.submissions.find_task", return_value=Task.objects.select_related("stage__lab").get(pk=q1.id)
    )
    assert answer(team_api, q1.id, "price")["lab"] is None


def test_submit_fix_flow_and_errors(team_api, api, running):
    fix_task = task("guided-demo", "main", "fix1")
    options = list(fix_task.options.order_by("order"))
    assert fix(api, fix_task.id, options[0].id)["error"] == "no_team"
    assert fix(team_api, fix_task.id, options[0].id)["error"] == "locked"
    answer(team_api, task("guided-demo", "main", "flag").id, flag_of(team_api.team["id"], "guided-demo"))
    other_option = task("chained-demo", "log", "fix1").options.first()
    assert fix(team_api, fix_task.id, other_option.id)["error"] == "bad_request"
    assert fix(team_api, fix_task.id, "nope")["error"] == "bad_request"
    assert fix(team_api, task("guided-demo", "main", "q1").id, options[0].id)["error"] == "bad_request"
    wrong = next(o for o in options if not o.correct)
    result = fix(team_api, fix_task.id, wrong.id)
    assert result["ok"] is True and result["correct"] is False
    assert fix(team_api, fix_task.id, next(o for o in options if o.correct).id)["error"] == "no_attempts_left"


def test_submit_fix_correct_then_already_done(team_api, running):
    fix_task = task("guided-demo", "main", "fix1")
    answer(team_api, task("guided-demo", "main", "flag").id, flag_of(team_api.team["id"], "guided-demo"))
    right = fix_task.options.get(correct=True)
    assert fix(team_api, fix_task.id, right.id)["pointsAwarded"] == 20
    assert fix(team_api, fix_task.id, right.id)["error"] == "already_done"


def test_aliased_answers_cannot_bypass_the_attempt_limit(team_api, running):
    q2 = task("guided-demo", "main", "q2")
    body = " ".join(f'a{i}: submitAnswer(taskId: "{q2.id}", answer: "w{i}") {{ ok error correct }}' for i in range(20))
    data = team_api(f"mutation {{ {body} }}")
    errors = [data[f"a{i}"]["error"] for i in range(20)]
    assert errors[:3] == [None] * 3
    assert set(errors[3:]) == {"no_attempts_left"}
    assert Attempt.objects.count() == 3


def test_aliased_flags_cannot_bypass_rate_limit(team_api, running):
    flag = task("guided-demo", "main", "flag")
    body = " ".join(
        f'a{i}: submitAnswer(taskId: "{flag.id}", answer: "w{i}") {{ ok error correct }}' for i in range(20)
    )
    data = team_api(f"mutation {{ {body} }}")
    errors = [data[f"a{i}"]["error"] for i in range(20)]
    assert errors[:5] == [None] * 5
    assert set(errors[5:]) == {"rate_limited"}
    assert Attempt.objects.count() == 5


def test_take_hint_and_errors(team_api, api, running):
    assert hint(api)["error"] == "no_team"
    assert hint(team_api, stage="nope")["error"] == "unknown_stage"
    assert hint(team_api, slug="x" * 500)["error"] == "unknown_stage"
    first = hint(team_api)
    assert first["ok"] is True and first["hint"] == "Look at the hidden fields."
    assert hint(team_api)["ok"] is True
    assert HintTaken.objects.count() == 1


def test_take_hint_event_not_running(team_api, labs):
    assert hint(team_api)["error"] == "unknown_stage"  # labs are hidden before the start
    event_service.start_event(None)
    event_service.pause_event()
    assert hint(team_api)["error"] == "event_not_running"


def test_take_hint_disabled_lab(team_api, running):
    Lab.objects.filter(slug="guided-demo").update(enabled=False)
    assert hint(team_api)["error"] == "unknown_stage"


# ---- facilitator mutations ----


def test_event_action(staff_api, labs):
    data = staff_api(
        "mutation { eventAction(action: START, durationMinutes: 30) { ok error event { state remainingSeconds } } }"
    )["eventAction"]
    assert data["ok"] is True
    assert data["event"]["state"] == "RUNNING"
    assert 1790 <= data["event"]["remainingSeconds"] <= 1800
    again = staff_api("mutation { eventAction(action: START) { ok error event { state } } }")["eventAction"]
    assert again == {"ok": False, "error": "invalid_state", "event": None}
    bad = staff_api("mutation { eventAction(action: START, durationMinutes: -5) { ok error } }")["eventAction"]
    assert bad["ok"] is False
    for action, state in (("PAUSE", "PAUSED"), ("RESUME", "RUNNING"), ("END", "ENDED"), ("RESET", "PENDING")):
        result = staff_api(f"mutation {{ eventAction(action: {action}) {{ ok event {{ state }} }} }}")["eventAction"]
        assert result == {"ok": True, "event": {"state": state}}


def test_event_action_rejects_unknown_enum(staff_api):
    response = staff_api.post({"query": "mutation { eventAction(action: DESTROY) { ok } }"})
    assert response.status_code == 400


def test_set_lab_enabled(staff_api, labs):
    query = "mutation($s: String!, $e: Boolean!) { setLabEnabled(slug: $s, enabled: $e) { ok error message } }"
    assert staff_api(query, {"s": "guided-demo", "e": False})["setLabEnabled"]["ok"] is True
    assert Lab.objects.get(slug="guided-demo").enabled is False
    assert staff_api(query, {"s": "nope", "e": True})["setLabEnabled"]["error"] == "unknown_lab"


def test_apply_lab_preset(staff_api, labs):
    query = "mutation($p: String!) { applyLabPreset(preset: $p) { ok error } }"
    assert staff_api(query, {"p": "none"})["applyLabPreset"]["ok"] is True
    assert not Lab.objects.filter(enabled=True).exists()
    assert staff_api(query, {"p": "all"})["applyLabPreset"]["ok"] is True
    assert not Lab.objects.filter(enabled=False).exists()
    assert staff_api(query, {"p": "session1"})["applyLabPreset"]["error"] == "bad_request"
    assert staff_api(query, {"p": "everything; DROP"})["applyLabPreset"]["error"] == "bad_request"


def test_set_solution_revealed(staff_api, labs):
    query = "mutation($s: String!, $r: Boolean!) { setSolutionRevealed(slug: $s, revealed: $r) { ok error } }"
    assert staff_api(query, {"s": "guided-demo", "r": True})["setSolutionRevealed"]["ok"] is True
    assert Lab.objects.get(slug="guided-demo").solution_revealed is True
    assert staff_api(query, {"s": "nope", "r": True})["setSolutionRevealed"]["error"] == "unknown_lab"


def test_set_default_lifetime(staff_api, labs):
    query = "mutation($m: Int!) { setDefaultLifetime(minutes: $m) { ok error } }"
    assert staff_api(query, {"m": 20})["setDefaultLifetime"]["ok"] is True
    assert staff_api("{ control { defaultLifetimeMinutes } }")["control"]["defaultLifetimeMinutes"] == 20
    assert staff_api(query, {"m": 0})["setDefaultLifetime"]["error"] == "invalid_lifetime"
    assert staff_api(query, {"m": 100000})["setDefaultLifetime"]["error"] == "invalid_lifetime"


def test_accept_answer_regrades(staff_api, team_api, running):
    q1 = task("guided-demo", "main", "q1")
    answer(team_api, q1.id, "cost")
    wrong = staff_api("{ control { wrongAnswers { taskId labSlug prompt answer count } } }")["control"]["wrongAnswers"]
    assert wrong == [
        {"taskId": str(q1.id), "labSlug": "guided-demo", "prompt": q1.prompt, "answer": "cost", "count": 1}
    ]
    query = "mutation($t: ID!, $a: String!) { acceptAnswer(taskId: $t, answer: $a) { ok error message } }"
    result = staff_api(query, {"t": str(q1.id), "a": "cost"})["acceptAnswer"]
    assert result["ok"] is True
    assert Completion.objects.filter(task=q1).count() == 1
    assert staff_api(query, {"t": "999999", "a": "x"})["acceptAnswer"]["error"] == "unknown_task"
    flag = task("guided-demo", "main", "flag")
    assert staff_api(query, {"t": str(flag.id), "a": "x"})["acceptAnswer"]["error"] == "bad_request"
    assert staff_api(query, {"t": str(q1.id), "a": "x" * 2000})["acceptAnswer"]["error"] == "bad_request"


def test_wrong_answers_limit_is_clamped(staff_api, team_api, running):
    for value in ("a1", "b1"):
        answer(team_api, task("guided-demo", "main", "q1").id, value)
    data = staff_api("{ control { one: wrongAnswers(limit: 1) { answer } neg: wrongAnswers(limit: -5) { answer } } }")
    assert len(data["control"]["one"]) == 1
    assert len(data["control"]["neg"]) == 1


def test_control_teams_and_labs(staff_api, team_api, running):
    data = staff_api(
        "{ control { event { state } labs { slug number title format enabled solutionRevealed } "
        "teams { id name joinCode score flags createdAt } } }"
    )["control"]
    assert data["event"] == {"state": "RUNNING"}
    assert data["labs"][0] == {
        "slug": "guided-demo",
        "number": 1,
        "title": data["labs"][0]["title"],
        "format": "GUIDED",
        "enabled": True,
        "solutionRevealed": False,
    }
    assert data["teams"][0]["joinCode"] == team_api.team["joinCode"]
    assert data["teams"][0]["score"] == 0


def test_control_foreign_flags(staff_api, team_api, other_api, running):
    flag = flag_of(team_api.team["id"], "guided-demo")
    answer(other_api, task("guided-demo", "main", "flag").id, flag)
    data = staff_api(
        "{ control { foreignFlags { labSlug stageKey submittedByTeamId submittedByTeamName ownerTeamId "
        "ownerTeamName createdAt } } }"
    )["control"]["foreignFlags"]
    assert len(data) == 1
    assert data[0]["labSlug"] == "guided-demo"
    assert data[0]["stageKey"] == "main"
    assert data[0]["submittedByTeamName"] == "Bravo"
    assert data[0]["ownerTeamId"] == team_api.team["id"]
    assert data[0]["ownerTeamName"] == "Alpha"


def test_control_foreign_flag_of_deleted_owner_is_dropped(staff_api, team_api, other_api, running):
    """flag_owner is SET_NULL on delete and the service only lists rows with an owner."""
    answer(other_api, task("guided-demo", "main", "flag").id, flag_of(team_api.team["id"], "guided-demo"))
    Team.objects.filter(pk=team_api.team["id"]).delete()
    assert staff_api("{ control { foreignFlags { ownerTeamId } } }")["control"]["foreignFlags"] == []


def test_delete_team_unknown(staff_api, labs):
    result = staff_api("mutation { deleteTeam(teamId: 12345) { ok error } }")["deleteTeam"]
    assert result == {"ok": False, "error": "unknown_team"}


def test_delete_team_when_spawner_is_down(staff_api, team_api, running):
    result = staff_api(f"mutation {{ deleteTeam(teamId: {team_api.team['id']}) {{ ok error message }} }}")["deleteTeam"]
    assert result["ok"] is True
    assert "could not be stopped" in result["message"]
    assert not Team.objects.exists()
    assert team_api("{ viewer { team { id } } }")["viewer"]["team"] is None


# ---- authorisation matrix ----

STAFF_MUTATIONS = {
    "eventAction": "eventAction(action: START) { ok error }",
    "setLabEnabled": 'setLabEnabled(slug: "guided-demo", enabled: false) { ok error }',
    "applyLabPreset": 'applyLabPreset(preset: "none") { ok error }',
    "setSolutionRevealed": 'setSolutionRevealed(slug: "guided-demo", revealed: true) { ok error }',
    "setDefaultLifetime": "setDefaultLifetime(minutes: 99) { ok error }",
    "deleteTeam": "deleteTeam(teamId: TEAM_ID) { ok error }",
    "acceptAnswer": 'acceptAnswer(taskId: "Q1", answer: "anything") { ok error }',
    "stopTeamInstance": 'stopTeamInstance(labSlug: "guided-demo", teamId: TEAM_ID) { ok error }',
}

CONTROL_FIELDS = {
    "event": "event { state }",
    "defaultLifetimeMinutes": "defaultLifetimeMinutes",
    "labs": "labs { slug }",
    "teams": "teams { joinCode }",
    "instances": "instances { teamName }",
    "wrongAnswers": "wrongAnswers { answer }",
    "foreignFlags": "foreignFlags { ownerTeamName }",
}


def _snapshot():
    return (
        list(Lab.objects.order_by("pk").values_list("enabled", "solution_revealed")),
        Team.objects.count(),
        list(Task.objects.order_by("pk").values_list("accepted_answers", flat=True)),
        event_service.get_event().state,
        event_service.get_event().default_lifetime_minutes,
    )


@pytest.mark.parametrize("name", sorted(STAFF_MUTATIONS))
@pytest.mark.parametrize("who", ["anonymous", "team"])
def test_staff_mutation_refused_for_non_staff(name, who, team_api, labs):
    browser = team_api if who == "team" else Api()
    q1 = task("guided-demo", "main", "q1")
    body = STAFF_MUTATIONS[name].replace("TEAM_ID", str(team_api.team["id"])).replace("Q1", str(q1.id))
    before = _snapshot()
    result = browser(f"mutation {{ {body} }}")[name]
    assert result == {"ok": False, "error": "not_staff"}
    assert _snapshot() == before


@pytest.mark.parametrize("name", sorted(STAFF_MUTATIONS))
def test_staff_mutation_allowed_for_staff(name, staff_api, team_api, labs):
    q1 = task("guided-demo", "main", "q1")
    body = STAFF_MUTATIONS[name].replace("TEAM_ID", str(team_api.team["id"])).replace("Q1", str(q1.id))
    result = staff_api(f"mutation {{ {body} }}")[name]
    if name == "stopTeamInstance":
        assert result == {"ok": False, "error": "spawner_error"}  # permitted; the spawner is down in tests
    else:
        assert result == {"ok": True, "error": None}


@pytest.mark.parametrize("field", sorted(CONTROL_FIELDS))
@pytest.mark.parametrize("who", ["anonymous", "team", "staff"])
def test_control_fields_staff_only(field, who, team_api, staff_api, running):
    browser = {"anonymous": Api(), "team": team_api, "staff": staff_api}[who]
    data = browser(f"{{ control {{ {CONTROL_FIELDS[field]} }} }}")
    if who == "staff":
        assert data["control"] is not None and field in data["control"]
    else:
        assert data == {"control": None}


@pytest.mark.parametrize(
    "body",
    [
        'submitAnswer(taskId: "1", answer: "x") { ok error }',
        'submitFix(taskId: "1", optionId: "1") { ok error }',
        'takeHint(labSlug: "guided-demo", stageKey: "main") { ok error }',
        "leaveTeam { ok error }",
    ],
)
@pytest.mark.parametrize("who", ["anonymous", "staff"])
def test_team_mutations_need_a_team(body, who, staff_api, labs, running):
    browser = staff_api if who == "staff" else Api()
    data = browser(f"mutation {{ {body} }}")
    assert next(iter(data.values())) == {"ok": False, "error": "no_team"}


@pytest.mark.parametrize("name", ["startInstance", "extendInstance", "restartInstance", "stopInstance"])
def test_instance_mutations_need_a_team_or_staff(name, staff_api, labs, running):
    body = f'mutation {{ {name}(labSlug: "guided-demo") {{ ok error }} }}'
    assert Api()(body)[name] == {"ok": False, "error": "no_team"}
    assert staff_api(body)[name] == {"ok": False, "error": "spawner_error"}  # permitted; the spawner is down in tests


def test_staff_control_does_not_leak_through_aliases(team_api, running):
    data = team_api("{ a: control { teams { joinCode } } b: control { labs { slug } } }")
    assert data == {"a": None, "b": None}


def test_team_cannot_use_another_teams_session_data(team_api, other_api, running):
    """Every team action uses the session's team; there is no team id argument to tamper with."""
    answer(other_api, task("guided-demo", "main", "q1").id, "price")
    assert not Completion.objects.filter(team_id=team_api.team["id"]).exists()


def _iso_in(minutes: int) -> str:
    from datetime import UTC, datetime, timedelta

    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def test_schedule_and_unschedule_start(staff_api, team_api, labs):
    data = staff_api(
        f'mutation {{ eventAction(action: SCHEDULE, startAt: "{_iso_in(5)}", durationMinutes: 30) '
        "{ ok error event { state startsAt startsInSeconds remainingSeconds } } }"
    )["eventAction"]
    assert data["ok"] is True
    assert data["event"]["state"] == "PENDING"
    assert data["event"]["startsAt"] is not None
    assert 290 <= data["event"]["startsInSeconds"] <= 300
    assert data["event"]["remainingSeconds"] is None

    # Teams see the countdown, and still no labs.
    seen = team_api("{ event { state startsInSeconds } labs { slug } }")
    assert seen["event"]["state"] == "PENDING"
    assert 290 <= seen["event"]["startsInSeconds"] <= 300
    assert seen["labs"] == []

    missing = staff_api("mutation { eventAction(action: SCHEDULE) { ok error } }")["eventAction"]
    assert missing == {"ok": False, "error": "invalid_start"}
    past = staff_api(f'mutation {{ eventAction(action: SCHEDULE, startAt: "{_iso_in(-5)}") {{ ok error }} }}')
    assert past["eventAction"] == {"ok": False, "error": "invalid_start"}

    cancelled = staff_api("mutation { eventAction(action: UNSCHEDULE) { ok event { startsAt startsInSeconds } } }")
    assert cancelled["eventAction"] == {"ok": True, "event": {"startsAt": None, "startsInSeconds": None}}


def test_schedule_is_staff_only(team_api):
    data = team_api(f'mutation {{ eventAction(action: SCHEDULE, startAt: "{_iso_in(1)}") {{ ok error }} }}')[
        "eventAction"
    ]
    assert data == {"ok": False, "error": "not_staff"}
    assert team_api("{ event { startsInSeconds } }")["event"]["startsInSeconds"] is None


def test_extend_session(staff_api, team_api, labs):
    staff_api("mutation { eventAction(action: START, durationMinutes: 30) { ok } }")
    data = staff_api(
        "mutation { eventAction(action: EXTEND, durationMinutes: 15) { ok error event { state remainingSeconds } } }"
    )["eventAction"]
    assert data["ok"] is True and data["event"]["state"] == "RUNNING"
    assert 44 * 60 <= data["event"]["remainingSeconds"] <= 45 * 60
    assert 44 * 60 <= team_api("{ event { remainingSeconds } }")["event"]["remainingSeconds"] <= 45 * 60
    missing = staff_api("mutation { eventAction(action: EXTEND) { ok error } }")["eventAction"]
    assert missing == {"ok": False, "error": "invalid_duration"}
    refused = team_api("mutation { eventAction(action: EXTEND, durationMinutes: 15) { ok error } }")["eventAction"]
    assert refused == {"ok": False, "error": "not_staff"}


def test_remove_the_time_limit(staff_api, team_api, labs):
    staff_api("mutation { eventAction(action: START, durationMinutes: 30) { ok } }")
    refused = team_api("mutation { eventAction(action: NO_LIMIT) { ok error } }")["eventAction"]
    assert refused == {"ok": False, "error": "not_staff"}
    data = staff_api("mutation { eventAction(action: NO_LIMIT) { ok event { state remainingSeconds endsAt } } }")
    assert data["eventAction"] == {"ok": True, "event": {"state": "RUNNING", "remainingSeconds": None, "endsAt": None}}
