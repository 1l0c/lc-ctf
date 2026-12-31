"""The schema matches the contract (platform/schema.graphql) and every field is authorised."""

import io
import re
from pathlib import Path

import graphene
import pytest
from django.core.management import call_command
from graphql import parse
from graphql.type import GraphQLEnumType, GraphQLInputObjectType, GraphQLObjectType, GraphQLScalarType
from graphql.utils.build_ast_schema import build_ast_schema

from ctf.graphql import mutations, types
from ctf.graphql.permissions import PERMISSIONS, STAFF, CtfMutation
from ctf.graphql.schema import Mutation, Query, schema
from ctf.management.commands.print_schema import schema_sdl

BACKEND = Path(__file__).resolve().parent.parent
CONTRACT = BACKEND.parent / "schema.graphql"
GENERATED = BACKEND / "schema.generated.graphql"

# graphql-core 2 predates SDL descriptions: drop "..." description lines before parsing.
_DESCRIPTION = re.compile(r'^\s*"(?:[^"\\]|\\.)*"\s*$', re.MULTILINE)


def sdl_schema(text: str):
    """Build a schema from SDL text (adds the schema block graphql-core 2 requires)."""
    text = _DESCRIPTION.sub("", text)
    if not re.search(r"^schema\s*\{", text, re.MULTILINE):
        text += "\nschema { query: Query mutation: Mutation }\n"
    return build_ast_schema(parse(text))


def contract_schema():
    return sdl_schema(CONTRACT.read_text())


def _type_kind(t) -> str:
    for cls, name in (
        (GraphQLObjectType, "object"),
        (GraphQLEnumType, "enum"),
        (GraphQLScalarType, "scalar"),
        (GraphQLInputObjectType, "input"),
    ):
        if isinstance(t, cls):
            return name
    return type(t).__name__


def contract_differences(contract, ours) -> list[str]:
    """Everything in the contract that our schema lacks or types differently."""
    problems = []
    ours_map = ours.get_type_map()
    for name, ctype in contract.get_type_map().items():
        if name.startswith("__"):
            continue
        otype = ours_map.get(name)
        if otype is None:
            problems.append(f"missing type {name}")
            continue
        if _type_kind(ctype) != _type_kind(otype):
            problems.append(f"{name}: kind {_type_kind(otype)} instead of {_type_kind(ctype)}")
            continue
        if isinstance(ctype, GraphQLEnumType):
            missing = {v.name for v in ctype.values} - {v.name for v in otype.values}
            problems += [f"enum {name} lacks {value}" for value in sorted(missing)]
        if isinstance(ctype, GraphQLObjectType):
            for fname, cfield in ctype.fields.items():
                ofield = otype.fields.get(fname)
                if ofield is None:
                    problems.append(f"missing field {name}.{fname}")
                    continue
                if str(cfield.type) != str(ofield.type):
                    problems.append(f"{name}.{fname}: {ofield.type} instead of {cfield.type}")
                for aname, carg in cfield.args.items():
                    oarg = ofield.args.get(aname)
                    if oarg is None:
                        problems.append(f"missing argument {name}.{fname}({aname})")
                        continue
                    if str(carg.type) != str(oarg.type):
                        problems.append(f"{name}.{fname}({aname}): {oarg.type} instead of {carg.type}")
                    if carg.default_value != oarg.default_value:
                        problems.append(f"{name}.{fname}({aname}) default {oarg.default_value!r}")
                for aname, oarg in ofield.args.items():
                    if aname not in cfield.args and "!" in str(oarg.type):
                        problems.append(f"extra required argument {name}.{fname}({aname})")
    return problems


def test_contract_parses():
    contract = contract_schema()
    assert "Lab" in contract.get_type_map()
    assert contract.get_type_map()["Control"].fields["wrongAnswers"].args["limit"].default_value == 50


def test_schema_implements_the_contract():
    assert contract_differences(contract_schema(), schema) == []


def test_schema_has_nothing_extra_on_contract_types():
    """Fields beyond the contract would be undocumented API surface."""
    contract = contract_schema().get_type_map()
    extra = []
    for name, otype in schema.get_type_map().items():
        if name.startswith("__") or name not in contract or not isinstance(otype, GraphQLObjectType):
            continue
        extra += [f"{name}.{f}" for f in otype.fields if f not in contract[name].fields]
    assert extra == []
    ours = {n for n in schema.get_type_map() if not n.startswith("__")}
    builtin = {"String", "Int", "Boolean", "ID", "Float"}
    assert ours - builtin - set(contract) == set()


def test_difference_checker_catches_changes():
    """The checker itself notices a nullability change, a missing field and a missing argument."""
    changed = (
        CONTRACT.read_text()
        .replace("joinCode: String\n", "joinCode: String!\n", 1)
        .replace("  tasksTotal: Int!\n", "", 1)
    )
    changed = changed.replace("lab(slug: String!): Lab", "lab(slug: String!, extra: Int): Lab")
    problems = contract_differences(sdl_schema(changed), schema)
    assert "Team.joinCode: String instead of String!" in problems
    assert "missing argument Query.lab(extra)" in problems
    reverse = contract_differences(contract_schema(), sdl_schema(changed))
    assert "missing field Lab.tasksTotal" in reverse


def test_print_schema_command_matches_the_generated_file():
    out = io.StringIO()
    call_command("print_schema", stdout=out)
    assert out.getvalue() == schema_sdl()
    assert GENERATED.read_text() == schema_sdl(), "run: manage.py print_schema --out schema.generated.graphql"
    generated = sdl_schema(GENERATED.read_text())
    assert contract_differences(contract_schema(), generated) == []


def test_print_schema_writes_a_file(tmp_path):
    target = tmp_path / "out.graphql"
    call_command("print_schema", out=target, stdout=io.StringIO())
    assert target.read_text() == schema_sdl()


# ---- authorisation is structural ----


def _object_types():
    seen = []
    for module in (types, mutations):
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, graphene.ObjectType) and value is not graphene.ObjectType:
                if not issubclass(value, graphene.Mutation):
                    seen.append(value)
    return [*seen, Query, Mutation]


def test_every_field_has_an_explicit_resolver_or_is_allow_listed():
    """A field resolved by attribute name must be explicitly allow-listed on its type."""
    missing = []
    for cls in _object_types():
        allowed = getattr(cls._meta.default_resolver, "allowed", None)
        assert allowed is not None, f"{cls.__name__} has no allow() default resolver"
        for name, field in cls._meta.fields.items():
            if field.resolver is None and not hasattr(cls, f"resolve_{name}") and name not in allowed:
                missing.append(f"{cls.__name__}.{name}")
    assert missing == []


@pytest.mark.parametrize(
    ("cls", "field"),
    [
        (types.LabType, "solution"),
        (types.StageType, "hint"),
        (types.TaskType, "explanation"),
        (types.TaskType, "options"),
        (types.FixOptionType, "why"),
        (types.FixOptionType, "correct"),
        (types.TeamType, "join_code"),
    ],
)
def test_sensitive_fields_are_never_allow_listed(cls, field):
    assert field not in cls._meta.default_resolver.allowed
    assert hasattr(cls, f"resolve_{field}")


def test_every_root_query_resolver_declares_a_permission():
    for name in Query._meta.fields:
        assert getattr(getattr(Query, f"resolve_{name}"), "ctf_permission", None) in PERMISSIONS, name


def test_every_control_resolver_is_staff_only():
    for name in types.ControlType._meta.fields:
        assert getattr(getattr(types.ControlType, f"resolve_{name}"), "ctf_permission", None) == STAFF, name


def test_every_mutation_is_a_ctf_mutation_with_a_permission():
    for name, field in Mutation._meta.fields.items():
        owner = field.resolver.__self__
        assert issubclass(owner, CtfMutation), name
        assert owner.permission in PERMISSIONS, name


def test_a_mutation_without_permission_cannot_be_defined():
    with pytest.raises(TypeError, match="permission"):

        class Forgotten(CtfMutation):
            Output = mutations.BasicPayload

            @classmethod
            def perform(cls, c):
                return None


def test_task_type_has_no_answer_field():
    fields = schema.get_type_map()["Task"].fields
    assert not {"acceptedAnswers", "answers", "answer", "answerType"} & set(fields)


def test_commit_and_advisory_types_mirror_the_lab_toml_sections():
    from ctf.services import labs_loader

    contract = contract_schema().get_type_map()
    assert str(contract["Lab"].fields["commits"].type) == "[Commit!]!"
    assert str(contract["Lab"].fields["advisories"].type) == "[Advisory!]!"
    camel = {"hash", "author", "date", "message", "diff"}
    assert set(contract["Commit"].fields) == camel == labs_loader._COMMIT_KEYS
    assert set(contract["Advisory"].fields) == labs_loader._ADVISORY_KEYS
    assert str(contract["Commit"].fields["date"].type) == "DateTime!"
    assert {v.name.lower() for v in contract["AdvisorySeverity"].values} == set(labs_loader.SEVERITIES)
    for cls in (types.CommitType, types.AdvisoryType):
        assert set(cls._meta.fields) <= {*cls._meta.default_resolver.allowed} | {
            name for name in cls._meta.fields if hasattr(cls, f"resolve_{name}")
        }
