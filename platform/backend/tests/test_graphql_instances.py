"""Spawner client (mocked HTTP layer) and instance mutations end to end against the fake spawner."""

import json
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from ctf.models import Lab, Team
from ctf.services import event as event_service
from ctf.services import flags, instances
from ctf.services.spawner_client import SpawnerClient, SpawnerError, parse_instance
from tests.gql import Api

pytestmark = pytest.mark.django_db

INSTANCE = "instance { state url port expiresAt remainingSeconds }"


def instance_json(**over):
    data = {
        "lab": "guided-demo",
        "team_id": 1,
        "state": "running",
        "port": 20017,
        "expires_at": (datetime.now(UTC) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z"),
        "remaining_seconds": 900,
    }
    return {**data, **over}


def mocked(handler) -> SpawnerClient:
    return SpawnerClient(base_url="http://spawner:9000", token="tok", transport=httpx.MockTransport(handler))


# ---- client with a mocked HTTP layer ----


def test_client_sends_token_and_parses_instances():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"instances": [instance_json(), instance_json(team_id=2)]})

    result = mocked(handler).list_instances(1)
    assert [i.team_id for i in result] == [1]  # entries of other teams are dropped
    assert seen[0].headers["X-Spawner-Token"] == "tok"
    assert seen[0].url == httpx.URL("http://spawner:9000/instances?team_id=1")
    assert result[0].port == 20017 and result[0].state == "running"


def test_client_list_all_teams():
    def handler(request):
        assert "team_id" not in request.url.params
        return httpx.Response(200, json={"instances": [instance_json(), instance_json(team_id=2)]})

    assert len(mocked(handler).list_instances()) == 2


def test_client_start_body():
    bodies = []

    def handler(request):
        bodies.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(200, json=instance_json())

    mocked(handler).start("guided-demo", 1, {"main": "FLAG{x}"}, 900)
    assert bodies == [
        (
            "POST",
            "/instances",
            {"lab": "guided-demo", "team_id": 1, "flags": {"main": "FLAG{x}"}, "lifetime_seconds": 900},
        )
    ]


def test_client_extend_restart_stop_paths():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        if request.method == "DELETE":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json=instance_json())

    client = mocked(handler)
    client.extend("guided-demo", 3, 600)
    client.restart("guided-demo", 3, {"main": "F"}, 900)
    client.stop("guided-demo", 3)
    assert calls == [
        ("POST", "/instances/guided-demo/3/extend", {"seconds": 600}),
        ("POST", "/instances/guided-demo/3/restart", {"flags": {"main": "F"}, "lifetime_seconds": 900}),
        ("DELETE", "/instances/guided-demo/3", None),
    ]


def test_client_quotes_path_segments():
    paths = []

    def handler(request):
        paths.append(request.url.raw_path)
        return httpx.Response(200, json={"ok": True})

    mocked(handler).stop("../../etc", 1)
    assert paths == [b"/instances/..%2F..%2Fetc/1"]


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (404, {"error": "unknown_lab", "message": "/srv/labs/x missing"}, "unknown_lab"),
        (503, {"error": "no_free_port", "message": "pool exhausted"}, "no_free_port"),
        (500, {"error": "start_failed", "message": "docker: permission denied /var/run/docker.sock"}, "start_failed"),
        (409, {"error": "not_running", "message": "x"}, "not_running"),
        (401, {"error": "unauthorized", "message": "x"}, "unauthorized"),
        (400, {"error": "bad_request", "message": "x"}, "bad_request"),
        (500, {"error": "weird_code", "message": "x"}, "bad_response"),
        (502, "<html>Bad gateway</html>", "bad_response"),
    ],
)
def test_client_maps_errors_to_safe_messages(status, body, code):
    def handler(request):
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    with pytest.raises(SpawnerError) as caught:
        mocked(handler).list_instances(1)
    assert caught.value.code == code
    assert "docker" not in caught.value.user_message and "/srv" not in caught.value.user_message


def test_client_connection_error_and_timeout():
    def refuse(request):
        raise httpx.ConnectError("refused")

    def slow(request):
        raise httpx.ReadTimeout("slow")

    for handler in (refuse, slow):
        with pytest.raises(SpawnerError) as caught:
            mocked(handler).list_instances(1)
        assert caught.value.code == "unavailable"


def test_client_uses_short_timeouts(settings):
    client = SpawnerClient()
    assert client.timeout == settings.CTF_SPAWNER_TIMEOUT
    assert client.base_url == settings.CTF_SPAWNER_URL


def test_client_real_timeout(settings):
    """A spawner that accepts but never answers fails within the timeout."""
    import socket
    import time

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = SpawnerClient(base_url=f"http://127.0.0.1:{server.getsockname()[1]}", token="t", timeout=0.3)
    started = time.monotonic()
    with pytest.raises(SpawnerError):
        client.list_instances(1)
    assert time.monotonic() - started < 3
    server.close()


def test_client_rejects_non_object_and_bad_lists():
    with pytest.raises(SpawnerError):
        mocked(lambda r: httpx.Response(200, json=[1, 2])).list_instances(1)
    with pytest.raises(SpawnerError):
        mocked(lambda r: httpx.Response(200, json={"instances": "nope"})).list_instances(1)
    malformed = {"instances": [{"lab": "x"}, instance_json(port="80; rm -rf"), instance_json()]}
    assert len(mocked(lambda r: httpx.Response(200, json=malformed)).list_instances(1)) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"state": "exploded"},
        {"port": 0},
        {"port": 70000},
        {"port": True},
        {"team_id": "1"},
        {"expires_at": "tomorrow"},
        {"lab": ""},
    ],
)
def test_parse_instance_validates(bad):
    with pytest.raises(SpawnerError):
        parse_instance(instance_json(**bad))


def test_healthy():
    assert mocked(lambda r: httpx.Response(200, json={"ok": True})).healthy() is True
    assert mocked(lambda r: httpx.Response(500, json={})).healthy() is False


# ---- end to end through GraphQL ----


def start(browser, slug="guided-demo"):
    return browser(f'mutation {{ startInstance(labSlug: "{slug}") {{ ok error message {INSTANCE} }} }}')[
        "startInstance"
    ]


def act(browser, name, slug="guided-demo"):
    return browser(f'mutation {{ {name}(labSlug: "{slug}") {{ ok error message {INSTANCE} }} }}')[name]


def lab_instance(browser, slug="guided-demo"):
    return browser(f'{{ lab(slug: "{slug}") {{ {INSTANCE} }} }}')["lab"]["instance"]


@pytest.fixture
def more_labs(labs, fake_spawner):
    """Two extra enabled labs (copies of the guided demo) to test the per-team limit."""
    # These tests exercise a limit of two; the session default is one.
    event_service.set_max_instances(2)
    base = Lab.objects.get(slug="guided-demo")
    for n, slug in ((50, "extra-one"), (51, "extra-two")):
        lab = Lab.objects.create(
            slug=slug,
            number=n,
            title=slug,
            category="c",
            tag="t",
            difficulty="easy",
            format="guided",
            enabled=True,
            description="d",
            lifetime_minutes=None,
        )
        lab.stages.create(key="main", title="t", hint="h")
        fake_spawner.labs.add(slug)
    return [base.slug, "chained-demo", "extra-one", "extra-two"]


def test_start_instance(team_api, running, fake_spawner):
    result = start(team_api)
    assert result["ok"] is True
    instance = result["instance"]
    assert instance["state"] == "RUNNING"
    assert instance["url"] == f"http://testserver:{instance['port']}"
    assert 20000 <= instance["port"] <= 20199
    assert 890 <= instance["remainingSeconds"] <= 900
    method, path, body = fake_spawner.requests[-1]
    team_id = team_api.team["id"]
    assert (method, path) == ("POST", "/instances")
    assert body == {
        "lab": "guided-demo",
        "team_id": team_id,
        "flags": {"main": flags.derive_flag(team_id, "guided-demo", "main")},
        "lifetime_seconds": 15 * 60,
    }
    assert lab_instance(team_api)["state"] == "RUNNING"


def test_chained_lab_sends_every_stage_flag(team_api, running, fake_spawner):
    assert start(team_api, "chained-demo")["ok"]
    body = fake_spawner.requests[-1][2]
    assert set(body["flags"]) == {"log", "idor", "admin"}
    assert body["lifetime_seconds"] == 30 * 60


def test_lifetime_uses_event_default_when_lab_has_none(team_api, running, fake_spawner):
    Lab.objects.filter(slug="guided-demo").update(lifetime_minutes=None)
    event_service.set_default_lifetime(20)
    start(team_api)
    assert fake_spawner.requests[-1][2]["lifetime_seconds"] == 1200


def test_start_is_idempotent(team_api, running, fake_spawner):
    first = start(team_api)
    second = start(team_api)
    assert second["ok"] is True
    assert second["instance"]["port"] == first["instance"]["port"]
    assert [r for r in fake_spawner.requests if r[0] == "POST"] == [fake_spawner.requests[1]]


def test_public_host_setting(team_api, running, fake_spawner, settings):
    settings.CTF_PUBLIC_HOST = "10.1.2.3"
    assert start(team_api)["instance"]["url"].startswith("http://10.1.2.3:")


def test_url_host_drops_the_request_port(team_api, running, fake_spawner, settings):
    settings.ALLOWED_HOSTS = ["127.0.0.1", "testserver"]
    url = team_api(
        f'mutation {{ startInstance(labSlug: "guided-demo") {{ {INSTANCE} }} }}', HTTP_HOST="127.0.0.1:8080"
    )["startInstance"]["instance"]["url"]
    assert url.startswith("http://127.0.0.1:2")


def test_disallowed_host_is_refused(team_api, running, fake_spawner):
    response = team_api.post({"query": "{ viewer { isStaff } }"}, HTTP_HOST="evil.example:8080")
    assert response.status_code == 400


def test_instance_limit(team_api, running, fake_spawner, more_labs):
    for slug in more_labs[:2]:
        assert start(team_api, slug)["ok"] is True
    result = start(team_api, more_labs[2])
    assert result["error"] == "instance_limit"
    assert result["instance"] is None
    act(team_api, "stopInstance", more_labs[0])
    assert start(team_api, more_labs[2])["ok"] is True


def test_instance_limit_names_the_running_labs_most_recent_first(team_api, running, fake_spawner, more_labs, clock):
    query = "mutation($l: String!) { startInstance(labSlug: $l) { ok error running { labSlug labTitle } } }"
    first = team_api(query, {"l": more_labs[0]})["startInstance"]
    assert first["ok"] is True and not first["running"]
    clock.advance(60)
    assert team_api(query, {"l": more_labs[1]})["startInstance"]["ok"] is True
    clock.advance(60)

    refused = team_api(query, {"l": more_labs[2]})["startInstance"]
    assert refused["error"] == "instance_limit"
    assert [r["labSlug"] for r in refused["running"]] == [more_labs[1], more_labs[0]]
    assert all(r["labTitle"] for r in refused["running"])

    # Restarting the older one makes it the most recent.
    act(team_api, "restartInstance", more_labs[0])
    clock.advance(60)
    again = team_api(query, {"l": more_labs[2]})["startInstance"]
    assert [r["labSlug"] for r in again["running"]] == [more_labs[0], more_labs[1]]


def test_instance_limit_is_per_team(team_api, other_api, running, fake_spawner, more_labs):
    for slug in more_labs[:2]:
        assert start(team_api, slug)["ok"]
    assert start(other_api, more_labs[2])["ok"] is True


@pytest.mark.django_db(transaction=True)
def test_instance_limit_holds_under_parallel_requests(team_api, running, fake_spawner, more_labs):
    """Concurrent starts by one team cannot exceed the limit (per-team lock)."""
    from django.db import connection

    team = Team.objects.get(pk=team_api.team["id"])
    results = []

    def go(slug):
        try:
            results.append(instances.start_instance(team, slug, "h"))
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(slug,)) for slug in more_labs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r.ok for r in results) == 2
    assert len(fake_spawner.instances) == 2


def test_aliased_starts_respect_the_limit(team_api, running, fake_spawner, more_labs):
    body = " ".join(f'a{i}: startInstance(labSlug: "{slug}") {{ ok error }}' for i, slug in enumerate(more_labs))
    data = team_api(f"mutation {{ {body} }}")
    assert [data[f"a{i}"]["ok"] for i in range(4)] == [True, True, False, False]
    assert data["a2"]["error"] == "instance_limit"


def test_restart_cooldown(team_api, running, fake_spawner, clock):
    start(team_api)
    result = act(team_api, "restartInstance")
    assert result["error"] == "cooldown"
    clock.advance(10)
    result = act(team_api, "restartInstance")
    assert result["ok"] is True and result["instance"]["state"] == "RUNNING"
    assert act(team_api, "restartInstance")["error"] == "cooldown"
    assert fake_spawner.requests[-1][1].endswith("/restart")


def test_stop_then_start_respects_cooldown(team_api, running, fake_spawner, clock):
    start(team_api)
    clock.advance(11)
    assert act(team_api, "stopInstance")["ok"] is True
    assert start(team_api)["error"] == "cooldown"
    clock.advance(10)
    assert start(team_api)["ok"] is True


def test_cooldown_is_per_lab_and_team(team_api, other_api, running, fake_spawner):
    event_service.set_max_instances(2)
    start(team_api)
    assert start(team_api, "chained-demo")["ok"] is True
    assert start(other_api)["ok"] is True


def test_extend(team_api, running, fake_spawner):
    before = start(team_api)["instance"]["remainingSeconds"]
    result = act(team_api, "extendInstance")
    assert result["ok"] is True
    assert result["instance"]["remainingSeconds"] >= before + 590
    assert fake_spawner.requests[-1][2] == {"seconds": 600}


def test_extend_not_running(team_api, running, fake_spawner):
    result = act(team_api, "extendInstance")
    assert result["error"] == "not_running"
    assert result["instance"]["state"] == "STOPPED"


def test_stop(team_api, running, fake_spawner):
    start(team_api)
    result = act(team_api, "stopInstance")
    assert result == {
        "ok": True,
        "error": None,
        "message": "Instance stopped.",
        "instance": {"state": "STOPPED", "url": None, "port": None, "expiresAt": None, "remainingSeconds": None},
    }
    assert lab_instance(team_api)["state"] == "STOPPED"
    assert not fake_spawner.instances


def test_stop_allowed_after_event_end_and_for_disabled_lab(team_api, running, fake_spawner):
    start(team_api)
    Lab.objects.filter(slug="guided-demo").update(enabled=False)
    event_service.end_event()
    assert act(team_api, "stopInstance")["ok"] is True


def test_stop_unknown_lab(team_api, running, fake_spawner):
    assert act(team_api, "stopInstance", "nope")["error"] == "lab_disabled"
    assert not [r for r in fake_spawner.requests if r[0] == "DELETE"]


@pytest.mark.parametrize("name", ["startInstance", "restartInstance", "extendInstance"])
def test_instance_actions_need_a_running_event(name, team_api, labs, fake_spawner):
    assert act(team_api, name)["error"] == "event_not_running"
    event_service.start_event(None)
    event_service.pause_event()
    assert act(team_api, name)["error"] == "event_not_running"
    assert not fake_spawner.requests


@pytest.mark.parametrize("name", ["startInstance", "restartInstance", "extendInstance"])
def test_instance_actions_need_an_enabled_lab(name, team_api, running, fake_spawner):
    Lab.objects.filter(slug="guided-demo").update(enabled=False)
    assert act(team_api, name)["error"] == "lab_disabled"
    for slug in ["nope", "../../x", "x" * 300]:
        assert act(team_api, name, slug)["error"] == "lab_disabled"
    assert not fake_spawner.requests


def test_spawner_down_lab_page_still_loads(team_api, running):
    """No fake spawner: the client points at a closed port."""
    lab = team_api(f"{{ labs {{ slug {INSTANCE} }} }}")["labs"]
    assert all(item["instance"]["state"] == "STOPPED" for item in lab)
    result = start(team_api)
    assert result["ok"] is False
    assert result["error"] == "spawner_error"
    assert result["message"] == "The instance service is not reachable; try again shortly."


def test_spawner_error_message_is_safe(team_api, running, fake_spawner):
    fake_spawner.fail_with = (500, "start_failed")
    result = start(team_api)
    assert result["error"] == "spawner_error"
    assert "docker" not in result["message"]
    fake_spawner.fail_with = (503, "no_free_port")
    assert "No free port" in start(team_api)["message"]


def test_wrong_token_is_spawner_error(team_api, running, fake_spawner, settings):
    settings.CTF_SPAWNER_TOKEN = "wrong"
    result = start(team_api)
    assert result["error"] == "spawner_error"
    assert "misconfigured" in result["message"]


def test_one_spawner_call_per_labs_page(team_api, running, fake_spawner):
    start(team_api)
    fake_spawner.requests.clear()
    team_api(f'{{ labs {{ slug {INSTANCE} }} a: lab(slug: "guided-demo") {{ {INSTANCE} }} }}')
    assert [r[:2] for r in fake_spawner.requests] == [("GET", f"/instances?team_id={team_api.team['id']}")]


def test_instances_are_per_team(team_api, other_api, running, fake_spawner):
    start(team_api)
    assert lab_instance(other_api)["state"] == "STOPPED"
    assert lab_instance(Api())["state"] == "STOPPED"


# ---- facilitator ----


def test_control_instances(staff_api, team_api, other_api, running, fake_spawner):
    start(team_api)
    start(other_api, "chained-demo")
    data = staff_api("{ control { instances { labSlug teamId teamName port remainingSeconds } } }")
    rows = data["control"]["instances"]
    assert [(r["labSlug"], r["teamName"]) for r in rows] == [("guided-demo", "Alpha"), ("chained-demo", "Bravo")]
    assert all(r["port"] >= 20000 and r["remainingSeconds"] > 0 for r in rows)


def test_control_instances_when_spawner_down(staff_api, running):
    assert staff_api("{ control { instances { teamName } } }")["control"]["instances"] == []


def test_stop_team_instance(staff_api, team_api, running, fake_spawner):
    start(team_api)
    query = "mutation($l: String!, $t: Int!) { stopTeamInstance(labSlug: $l, teamId: $t) { ok error } }"
    result = staff_api(query, {"l": "guided-demo", "t": team_api.team["id"]})["stopTeamInstance"]
    assert result == {"ok": True, "error": None}
    assert not fake_spawner.instances
    assert staff_api(query, {"l": "nope", "t": team_api.team["id"]})["stopTeamInstance"]["error"] == "unknown_lab"
    assert staff_api(query, {"l": "guided-demo", "t": 99999})["stopTeamInstance"]["error"] == "unknown_team"


def test_facilitator_tests_a_closed_lab_before_the_session(staff_api, labs, fake_spawner):
    """No team, session PENDING, lab switched off: the facilitator still gets a working instance."""
    Lab.objects.update(enabled=False)
    result = start(staff_api)
    assert result["ok"] is True and result["instance"]["state"] == "RUNNING"
    owner = instances.FACILITATOR_ID
    assert fake_spawner.requests[-1][2]["team_id"] == owner
    assert fake_spawner.requests[-1][2]["flags"] == {"main": flags.derive_flag(owner, "guided-demo", "main")}
    assert lab_instance(staff_api)["state"] == "RUNNING"
    assert act(staff_api, "extendInstance")["ok"] is True
    assert act(staff_api, "restartInstance")["error"] == "cooldown"
    rows = staff_api("{ control { instances { teamId teamName } } }")["control"]["instances"]
    assert rows == [{"teamId": owner, "teamName": "Facilitator test"}]
    assert act(staff_api, "stopInstance")["ok"] is True
    assert not fake_spawner.instances
    assert not Team.objects.exists()


def test_facilitator_instance_is_separate_from_teams(staff_api, team_api, running, fake_spawner):
    """The test instance is not a team's, does not use a team's limit, and its flag scores nothing."""
    start(staff_api)
    assert lab_instance(team_api)["state"] == "STOPPED"
    assert start(team_api)["ok"] is True
    task = Lab.objects.get(slug="guided-demo").stages.get().tasks.get(kind="flag")
    flag = flags.derive_flag(instances.FACILITATOR_ID, "guided-demo", "main")
    query = "mutation($t: ID!, $a: String!) { submitAnswer(taskId: $t, answer: $a) { correct } }"
    assert team_api(query, {"t": str(task.id), "a": flag})["submitAnswer"]["correct"] is False


def test_facilitator_instance_limit(staff_api, fake_spawner, more_labs):
    for slug in more_labs[:3]:
        assert start(staff_api, slug)["ok"] is True
    result = start(staff_api, more_labs[3])
    assert (result["error"], result["message"]) == ("instance_limit", "You already run 3 instance(s); stop one first.")


def test_facilitator_in_a_team_follows_the_team_rules(staff_api, labs, fake_spawner):
    staff_api.create_team("Staff team")
    assert start(staff_api)["error"] == "event_not_running"


def test_control_stops_a_facilitator_instance(staff_api, labs, fake_spawner):
    start(staff_api)
    result = staff_api(
        f'mutation {{ stopTeamInstance(labSlug: "guided-demo", teamId: {instances.FACILITATOR_ID}) {{ ok }} }}'
    )
    assert result["stopTeamInstance"]["ok"] is True and not fake_spawner.instances


def test_anonymous_cannot_start_an_instance(api, labs, running, fake_spawner):
    assert start(api)["error"] == "no_team"
    assert not fake_spawner.instances


def test_delete_team_stops_its_instances(staff_api, team_api, other_api, running, fake_spawner):
    start(team_api)
    start(team_api, "chained-demo")
    start(other_api)
    result = staff_api(f"mutation {{ deleteTeam(teamId: {team_api.team['id']}) {{ ok error message }} }}")
    assert result["deleteTeam"] == {"ok": True, "error": None, "message": "Team deleted."}
    assert list(fake_spawner.instances) == [("guided-demo", other_api.team["id"])]
    assert not Team.objects.filter(pk=team_api.team["id"]).exists()


def test_restart_with_nothing_running_starts_the_lab(team_api, running, fake_spawner):
    result = act(team_api, "restartInstance")
    assert result["ok"] is True and result["instance"]["state"] == "RUNNING"
    assert list(fake_spawner.instances) == [("guided-demo", team_api.team["id"])]


def test_extend_against_spawner_not_running(team_api, running, fake_spawner, mocker):
    """The spawner's own not_running (an instance that expired in between) maps to not_running."""
    start(team_api)
    fake_spawner.instances.clear()
    mocker.patch(
        "ctf.services.spawner_client.SpawnerClient.list_instances",
        return_value=[parse_instance(instance_json(team_id=team_api.team["id"]))],
    )
    result = act(team_api, "extendInstance")
    assert result["error"] == "not_running"
    assert result["instance"]["state"] == "STOPPED"


def test_spawner_internal_error(team_api, running, fake_spawner):
    fake_spawner.fail_with = (500, "internal")
    result = start(team_api)
    assert result["error"] == "spawner_error"
    assert result["message"] == "The instance service had an internal error; try again."


def test_default_limit_is_one_instance_per_team(team_api, running, fake_spawner, labs):
    assert start(team_api, "guided-demo")["ok"] is True
    refused = team_api('mutation { startInstance(labSlug: "chained-demo") { ok error running { labSlug } } }')[
        "startInstance"
    ]
    assert refused["error"] == "instance_limit"
    assert refused["running"] == [{"labSlug": "guided-demo"}]


def test_facilitator_sets_the_instance_limit(staff_api, team_api, running, fake_spawner, labs):
    assert staff_api("{ control { maxInstances } }")["control"]["maxInstances"] == 1
    query = "mutation($n: Int!) { setMaxInstances(count: $n) { ok error } }"
    assert staff_api(query, {"n": 2})["setMaxInstances"] == {"ok": True, "error": None}
    assert staff_api("{ control { maxInstances } }")["control"]["maxInstances"] == 2
    assert start(team_api, "guided-demo")["ok"] is True
    assert start(team_api, "chained-demo")["ok"] is True

    for bad in (0, -1, 11):
        assert staff_api(query, {"n": bad})["setMaxInstances"]["error"] == "invalid_limit"
    assert team_api(query, {"n": 5})["setMaxInstances"]["error"] == "not_staff"

    # Lowering the limit does not stop what is running; it applies to the next start.
    assert staff_api(query, {"n": 1})["setMaxInstances"]["ok"] is True
    assert len(fake_spawner.instances) == 2
