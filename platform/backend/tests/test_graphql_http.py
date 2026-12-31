"""HTTP rules of /graphql: CSRF, methods, batching, limits, introspection and error masking."""

import json

import pytest
from django.test import Client

from ctf.graphql import limits
from ctf.graphql.limits import LimitError, check_document
from ctf.models import Team
from graphql import parse
from tests.gql import Api

pytestmark = pytest.mark.django_db


# ---- CSRF and session ----


def test_csrf_endpoint_returns_token_and_sets_cookie(api):
    response = api.client.get("/api/csrf/")
    assert response.status_code == 200
    token = response.json()["csrfToken"]
    assert token
    assert "ctf_platform_csrf" in response.cookies
    assert "no-store" in response["Cache-Control"] or "no-cache" in response["Cache-Control"]


def test_post_without_csrf_token_is_rejected(api):
    response = api.post({"query": "{ viewer { isStaff } }"}, csrf=False)
    assert response.status_code == 403


def test_post_with_wrong_csrf_token_is_rejected(api):
    api.csrf()
    response = api.client.post(
        "/graphql",
        data=json.dumps({"query": "{ viewer { isStaff } }"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN="x" * 32,
    )
    assert response.status_code == 403


def test_mutation_without_csrf_does_nothing(api, labs):
    response = api.post({"query": 'mutation { createTeam(name: "Evil") { ok } }'}, csrf=False)
    assert response.status_code == 403
    assert not Team.objects.exists()


def test_post_with_csrf_token_works(api):
    assert api("{ viewer { isStaff team { id } } }") == {"viewer": {"isStaff": False, "team": None}}


def test_session_cookie_is_httponly(api, labs):
    api.create_team("Alpha")
    cookie = api.client.cookies["ctf_platform_session"]
    assert cookie["httponly"]


# ---- methods, content types, batching ----


def test_get_is_not_allowed(api):
    response = api.client.get("/graphql", {"query": "{ viewer { isStaff } }"})
    assert response.status_code == 405


def test_get_mutation_is_not_allowed(api):
    response = api.client.get("/graphql", {"query": 'mutation { createTeam(name: "x") { ok } }'})
    assert response.status_code == 405
    assert not Team.objects.exists()


def test_graphiql_is_not_served(api):
    response = api.client.get("/graphql", HTTP_ACCEPT="text/html")
    assert response.status_code == 405
    assert b"graphiql" not in response.content.lower()


def test_batched_request_is_rejected(api):
    body = [{"query": "{ viewer { isStaff } }"}, {"query": "{ viewer { isStaff } }"}]
    response = api.post(body)
    assert response.status_code == 400
    assert response.json()["errors"][0]["message"] == "Batched requests are not supported."


def test_batched_mutations_are_rejected_without_running(api, labs):
    body = [{"query": f'mutation {{ createTeam(name: "T{i}") {{ ok }} }}'} for i in range(5)]
    assert api.post(body).status_code == 400
    assert not Team.objects.exists()


def test_form_encoded_body_is_rejected(api):
    response = api.post(
        "query=%7B%20viewer%20%7B%20isStaff%20%7D%20%7D", content_type="application/x-www-form-urlencoded"
    )
    assert response.status_code == 415


def test_invalid_json_is_rejected(api):
    response = api.post("{not json", content_type="application/json")
    assert response.status_code == 400


def test_non_object_json_is_rejected(api):
    assert api.post("42", content_type="application/json").status_code == 400


def test_missing_query_is_rejected(api):
    assert api.post({"variables": {}}).status_code == 400


def test_variables_must_be_an_object(api):
    response = api.post({"query": "{ viewer { isStaff } }", "variables": [1, 2]})
    assert response.status_code == 400


def test_syntax_error_is_reported(api):
    response = api.post({"query": "{ viewer { "})
    assert response.status_code == 400
    assert "Syntax Error" in response.json()["errors"][0]["message"]


def test_responses_are_not_cached(api):
    response = api.post({"query": "{ viewer { isStaff } }"})
    assert response["Cache-Control"] == "no-store"


# ---- limits ----


def test_depth_within_limit_is_accepted(team_api):
    query = "{ labs { stages { tasks { options { id why } } } } }"  # depth 5
    assert "labs" in team_api(query)


def test_depth_eight_is_accepted():
    check_document(parse("{ a { b { c { d { e { f { g { h } } } } } } } }"), allow_introspection=False)


def test_depth_nine_is_rejected_before_execution():
    with pytest.raises(LimitError, match="too deep"):
        check_document(parse("{ a { b { c { d { e { f { g { h { i } } } } } } } } }"), allow_introspection=False)


def test_real_deep_query_is_rejected_over_http(team_api, labs):
    # submitAnswer(1) > lab(2) > stages(3) > tasks(4) > options(5) > id(6) is fine.
    ok = 'mutation { submitAnswer(taskId: "1", answer: "x") { lab { stages { tasks { options { id } } } } } }'
    assert "errors" not in team_api.run(ok)
    response = team_api.post({"query": "{ a { b { c { d { e { f { g { h { i } } } } } } } } }"})
    assert response.status_code == 400
    assert "too deep" in response.json()["errors"][0]["message"]


def test_depth_counts_through_fragments(api):
    query = """
      query { ...A }
      fragment A on Query { a { ...B } }
      fragment B on X { b { c { d { e { f { g { h { i } } } } } } } }
    """
    with pytest.raises(LimitError, match="too deep"):
        check_document(parse(query), allow_introspection=False)
    response = api.post({"query": query})
    assert response.status_code == 400
    assert "too deep" in response.json()["errors"][0]["message"]


def test_depth_counts_through_inline_fragments():
    query = "{ a { ... on X { b { c { d { e { f { g { h { i } } } } } } } } } }"
    with pytest.raises(LimitError, match="too deep"):
        check_document(parse(query), allow_introspection=False)


def test_fragment_cycles_are_rejected():
    query = "query { ...A } fragment A on Query { viewer { ...B } } fragment B on Viewer { team { ...A } }"
    with pytest.raises(LimitError):
        check_document(parse(query), allow_introspection=False)


def test_thirty_aliases_are_accepted(api):
    query = "{ " + " ".join(f"v{i}: viewer {{ isStaff }}" for i in range(30)) + " }"
    data = api(query)
    assert len(data) == 30


def test_thirty_one_aliases_are_rejected(api):
    query = "{ " + " ".join(f"v{i}: viewer {{ isStaff }}" for i in range(31)) + " }"
    response = api.post({"query": query})
    assert response.status_code == 400
    assert "Too many aliases" in response.json()["errors"][0]["message"]


def test_aliases_in_fragments_count(api):
    fragment = "fragment F on Query { " + " ".join(f"v{i}: viewer {{ isStaff }}" for i in range(20)) + " }"
    query = "{ ...F " + " ".join(f"w{i}: event {{ state }}" for i in range(11)) + " } " + fragment
    response = api.post({"query": query})
    assert response.status_code == 400
    assert "Too many aliases" in response.json()["errors"][0]["message"]


def test_aliases_count_once_per_fragment_use():
    """A fragment with 6 aliases spread under 6 aliased parents runs 36 aliased fields."""
    fragment = "fragment F on Lab { " + " ".join(f"s{i}: slug" for i in range(6)) + " }"
    query = "{ " + " ".join(f"l{i}: labs {{ ...F }}" for i in range(6)) + " } " + fragment
    with pytest.raises(LimitError, match="Too many aliases"):
        check_document(parse(query), allow_introspection=False)


def test_aliases_in_unused_operations_count():
    a = "query A { " + " ".join(f"v{i}: viewer {{ isStaff }}" for i in range(20)) + " }"
    b = "query B { " + " ".join(f"v{i}: viewer {{ isStaff }}" for i in range(20)) + " }"
    with pytest.raises(LimitError, match="Too many aliases"):
        check_document(parse(a + b), allow_introspection=False)


def test_exponential_fragment_fan_out_is_bounded():
    parts = ["fragment F0 on Query { viewer { isStaff } }"]
    for i in range(1, 20):
        parts.append(f"fragment F{i} on Query {{ ...F{i - 1} ...F{i - 1} }}")
    query = "{ ...F19 } " + " ".join(parts)
    with pytest.raises(LimitError, match="too complex"):
        check_document(parse(query), allow_introspection=False)


def test_hundreds_of_aliased_submit_answers_are_rejected(team_api, running):
    task_id = team_api("{ labs { stages { tasks { id kind } } } }")["labs"][0]["stages"][0]["tasks"][0]["id"]
    body = " ".join(f'a{i}: submitAnswer(taskId: "{task_id}", answer: "guess{i}") {{ ok correct }}' for i in range(300))
    response = team_api.post({"query": f"mutation {{ {body} }}"})
    assert response.status_code == 400
    assert "Too many aliases" in response.json()["errors"][0]["message"]
    from ctf.models import Attempt

    assert not Attempt.objects.exists()


def test_hundreds_of_aliased_join_teams_are_rejected(api, labs):
    body = " ".join(f'a{i}: joinTeam(code: "AAAA{i:04d}") {{ ok }}' for i in range(500))
    response = api.post({"query": f"mutation {{ {body} }}"})
    assert response.status_code == 400
    assert "Too many aliases" in response.json()["errors"][0]["message"]
    from ctf.models import RateLimitHit

    assert not RateLimitHit.objects.exists()


def test_thirty_aliased_join_teams_are_still_rate_limited(api, labs, settings):
    """Within the alias limit, every guess counts towards the join rate limit."""
    body = " ".join(f'a{i}: joinTeam(code: "AAAA{i:04d}") {{ ok error }}' for i in range(30))
    data = api(f"mutation {{ {body} }}")
    errors = [data[f"a{i}"]["error"] for i in range(30)]
    session_limit = settings.CTF_RATE_LIMITS["join_session"][0]
    assert errors[:session_limit] == ["bad_code"] * session_limit
    assert set(errors[session_limit:]) == {"rate_limited"}


def test_query_size_limit(api):
    query = "{ viewer { isStaff } }" + " " * limits.MAX_QUERY_LENGTH
    response = api.post({"query": query})
    assert response.status_code == 400
    assert "too large" in response.json()["errors"][0]["message"]


def test_deeply_nested_text_does_not_crash(api):
    query = "{" * 5000 + "}" * 5000
    response = api.post({"query": query})
    assert response.status_code == 400
    assert response.json()["errors"]


# ---- introspection ----


@pytest.mark.parametrize(
    "query",
    [
        "{ __schema { types { name } } }",
        '{ __type(name: "Lab") { fields { name } } }',
        "query { ...F } fragment F on Query { __schema { queryType { name } } }",
        '{ viewer { ... on Viewer { team { __typename } } } __type(name: "Task") { name } }',
    ],
)
def test_introspection_is_disabled(api, query):
    response = api.post({"query": query})
    assert response.status_code == 400
    assert response.json()["errors"][0]["message"] == "Introspection is disabled."


def test_typename_is_allowed(api):
    assert api("{ viewer { __typename } }") == {"viewer": {"__typename": "Viewer"}}


def test_introspection_is_allowed_in_debug(api, settings):
    settings.DEBUG = True
    data = api("{ __schema { queryType { name } } }")
    assert data["__schema"]["queryType"]["name"] == "Query"


# ---- error masking ----


def test_resolver_exception_is_masked(team_api, mocker, caplog):
    mocker.patch("ctf.graphql.context.RequestContext.visible_labs", side_effect=RuntimeError("secret /etc/passwd"))
    response = team_api.post({"query": "{ labs { slug } }"})
    body = response.json()
    assert body["errors"][0]["message"] == "Internal server error."
    assert "passwd" not in json.dumps(body)


def test_mutation_exception_becomes_server_error_payload(team_api, running, mocker):
    mocker.patch("ctf.services.submissions.submit_answer", side_effect=RuntimeError("db path /data/x.sqlite3"))
    data = team_api('mutation { submitAnswer(taskId: "1", answer: "x") { ok error message } }')
    assert data["submitAnswer"] == {"ok": False, "error": "server_error", "message": "Something went wrong; try again."}


def test_validation_errors_are_shown(api):
    response = api.post({"query": "{ viewer { nope } }"})
    assert response.status_code == 400
    assert "nope" in response.json()["errors"][0]["message"]


def test_wrong_argument_type_is_a_validation_error(api):
    response = api.post({"query": "mutation($c: Int!) { joinTeam(code: $c) { ok } }", "variables": {"c": 1}})
    assert response.status_code == 400


def test_unexpected_view_error_is_generic(api, mocker):
    mocker.patch("ctf.graphql.view.CtfGraphQLView.get_response", side_effect=RuntimeError("boom /srv"))
    response = api.post({"query": "{ viewer { isStaff } }"})
    assert response.status_code == 500
    assert response.json() == {"errors": [{"message": "Internal server error."}]}


def test_csrf_trusted_origin_check(db, settings):
    """A cross-origin POST with a valid token pair is still refused (Origin check)."""
    browser = Api(Client(enforce_csrf_checks=True))
    browser.csrf()
    response = browser.post({"query": "{ viewer { isStaff } }"}, HTTP_ORIGIN="http://evil.example")
    assert response.status_code == 403
