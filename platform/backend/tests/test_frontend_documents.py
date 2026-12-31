"""Every GraphQL document of the frontend (platform/frontend/app/services/*.ts) works against this backend.

The documents are extracted from the TypeScript sources (template literals with `${FRAGMENT}`
interpolations, and the `payload(name)` helper of the instance service), validated against the
schema and the request limits, and executed end to end.
"""

import re
from pathlib import Path

import pytest
from graphql import parse
from graphql.validation import validate

from ctf.graphql.limits import check_document
from ctf.graphql.schema import schema
from tests.helpers import flag_of, task

SERVICES = Path(__file__).resolve().parents[2] / "frontend" / "app" / "services"
_CONST = re.compile(r"export const (\w+) = (?:gql)?`(.*?)`", re.DOTALL)
_PAYLOAD = re.compile(r"const payload = \(name: string\) => gql`(.*?)`", re.DOTALL)

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(not SERVICES.is_dir(), reason="frontend sources not present"),
]


def _expand(text: str, constants: dict[str, str]) -> str:
    for _ in range(5):
        text = re.sub(r"\$\{(\w+)\}", lambda m: constants.get(m.group(1), m.group(0)), text)
    return text


def frontend_documents() -> dict[str, str]:
    """``{name: document}`` for every exported query and mutation of the services."""
    sources = {path.name: path.read_text() for path in sorted(SERVICES.glob("*.ts"))}
    constants: dict[str, str] = {}
    for text in sources.values():
        constants.update(dict(_CONST.findall(text)))
    for _ in range(3):
        constants = {name: _expand(body, constants) for name, body in constants.items()}
    documents = {name: body for name, body in constants.items() if re.match(r"\s*(query|mutation)\b", body)}
    for text in sources.values():
        match = _PAYLOAD.search(text)
        if not match:
            continue
        for field in ("startInstance", "extendInstance", "restartInstance", "stopInstance"):
            body = match.group(1).replace("${name[0]!.toUpperCase()}${name.slice(1)}", field[0].upper() + field[1:])
            documents[field] = _expand(body.replace("${name}", field), constants)
    return documents


def test_documents_were_found():
    names = set(frontend_documents())
    expected = {
        "VIEWER_QUERY", "CREATE_TEAM_MUTATION", "JOIN_TEAM_MUTATION", "LEAVE_TEAM_MUTATION",
        "EVENT_QUERY", "SESSION_QUERY", "LABS_QUERY", "LAB_QUERY", "LAB_STATE_QUERY",
        "SUBMIT_ANSWER_MUTATION", "SUBMIT_FIX_MUTATION", "TAKE_HINT_MUTATION",
        "startInstance", "extendInstance", "restartInstance", "stopInstance",
    }  # fmt: skip
    assert expected <= names, expected - names


@pytest.mark.parametrize("name", sorted(frontend_documents()) if SERVICES.is_dir() else [])
def test_document_is_valid_and_within_limits(name):
    document = parse(frontend_documents()[name])
    assert validate(schema, document) == []
    check_document(document, allow_introspection=False)


def test_documents_execute(make_api, labs, running, fake_spawner, clock):
    docs = frontend_documents()
    browser = make_api()
    run = browser.run

    assert "errors" not in run(docs["VIEWER_QUERY"])
    created = run(docs["CREATE_TEAM_MUTATION"], {"name": "Frontend"})["data"]["createTeam"]
    assert created["ok"] and created["team"]["joinCode"]
    team_id = created["team"]["id"]

    session = run(docs["SESSION_QUERY"])["data"]
    assert session["viewer"]["team"]["name"] == "Frontend"
    assert run(docs["EVENT_QUERY"])["data"]["event"]["state"] == "RUNNING"
    labs_data = run(docs["LABS_QUERY"])["data"]["labs"]
    assert [lab["slug"] for lab in labs_data] == ["guided-demo", "chained-demo"]
    lab = run(docs["LAB_QUERY"], {"slug": "guided-demo"})["data"]["lab"]
    assert lab["sourceFiles"] and lab["instance"]["state"] == "STOPPED"
    assert run(docs["LAB_STATE_QUERY"], {"slug": "guided-demo"})["data"]["lab"]["slug"] == "guided-demo"

    wrong = run(docs["SUBMIT_ANSWER_MUTATION"], {"taskId": str(task("guided-demo", "main", "q1").id), "answer": "no"})
    assert wrong["data"]["submitAnswer"]["ok"] is True and wrong["data"]["submitAnswer"]["correct"] is False
    flag = run(
        docs["SUBMIT_ANSWER_MUTATION"],
        {"taskId": str(task("guided-demo", "main", "flag").id), "answer": flag_of(team_id, "guided-demo")},
    )["data"]["submitAnswer"]
    assert flag["correct"] is True and flag["lab"]["stages"][0]["flagCaptured"] is True
    fix_task = task("guided-demo", "main", "fix1")
    fixed = run(docs["SUBMIT_FIX_MUTATION"], {"taskId": str(fix_task.id), "optionId": str(fix_task.options.first().id)})
    assert fixed["data"]["submitFix"]["ok"] is True
    hint_task = str(task("guided-demo", "main", "q1").id)
    assert run(docs["TAKE_HINT_MUTATION"], {"taskId": hint_task})["data"]["takeTaskHint"]["ok"]

    for field in ("startInstance", "extendInstance", "restartInstance", "stopInstance"):
        clock.advance(11)  # the 10-second cooldown between start and restart
        result = run(docs[field], {"labSlug": "chained-demo"})
        assert "errors" not in result, (field, result)
        assert result["data"][field]["ok"] is True, (field, result)

    assert run(docs["LEAVE_TEAM_MUTATION"])["data"]["leaveTeam"]["ok"] is True
    joined = run(docs["JOIN_TEAM_MUTATION"], {"code": created["team"]["joinCode"]})["data"]["joinTeam"]
    assert joined["ok"] is True
