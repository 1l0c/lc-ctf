"""Hand-written request limits (Graphene 2 has none), checked on the parsed document before execution.

- Depth: at most ``MAX_DEPTH`` nested fields, with fragments expanded.
- Aliases: at most ``MAX_ALIASES`` aliased fields per request, counted both over the whole
  document text (every operation and fragment definition) and over the executed operation with
  every fragment spread expanded where it is used (so a fragment of aliases spread under several
  aliased parents counts once per use). The larger count applies.
- Introspection (``__schema``, ``__type``) only when allowed (debug). ``__typename`` is fine.
- A budget on visited selections stops exponential fragment fan-out from costing CPU.
"""

from dataclasses import dataclass

from graphql.language import ast

MAX_DEPTH = 8
MAX_ALIASES = 30
MAX_QUERY_LENGTH = 20_000
MAX_VISITED = 5_000
INTROSPECTION_FIELDS = frozenset({"__schema", "__type"})


class LimitError(Exception):
    """The document breaks a limit; the message is shown to the client."""


@dataclass
class _Walk:
    fragments: dict[str, ast.FragmentDefinition]
    allow_introspection: bool
    aliases: int = 0
    visited: int = 0


def _selections(node) -> list:
    selection_set = getattr(node, "selection_set", None)
    return list(selection_set.selections) if selection_set else []


def _walk(walk: _Walk, selections: list, depth: int, stack: tuple[str, ...]) -> None:
    for selection in selections:
        walk.visited += 1
        if walk.visited > MAX_VISITED:
            raise LimitError("The query is too complex.")
        if isinstance(selection, ast.Field):
            name = selection.name.value
            if name in INTROSPECTION_FIELDS and not walk.allow_introspection:
                raise LimitError("Introspection is disabled.")
            if selection.alias is not None:
                walk.aliases += 1
                if walk.aliases > MAX_ALIASES:
                    raise LimitError(f"Too many aliases: at most {MAX_ALIASES} per request.")
            if depth + 1 > MAX_DEPTH:
                raise LimitError(f"The query is too deep: at most {MAX_DEPTH} levels.")
            _walk(walk, _selections(selection), depth + 1, stack)
        elif isinstance(selection, ast.InlineFragment):
            _walk(walk, _selections(selection), depth, stack)
        elif isinstance(selection, ast.FragmentSpread):
            name = selection.name.value
            if name in stack:
                raise LimitError("Fragments must not form cycles.")
            fragment = walk.fragments.get(name)
            if fragment is not None:  # an unknown fragment is reported by validation
                _walk(walk, _selections(fragment), depth, (*stack, name))


def _static_aliases(node) -> int:
    count = 0
    pending = [node]
    while pending:
        current = pending.pop()
        if isinstance(current, ast.Field) and current.alias is not None:
            count += 1
        pending.extend(_selections(current))
    return count


def check_document(document: ast.Document, allow_introspection: bool) -> None:
    """Raise ``LimitError`` when the document breaks a limit.

    Every operation is checked (not only the one named by ``operationName``), so nothing slips
    through by choosing which operation runs.
    """
    fragments = {d.name.value: d for d in document.definitions if isinstance(d, ast.FragmentDefinition)}
    static = sum(_static_aliases(d) for d in document.definitions)
    if static > MAX_ALIASES:
        raise LimitError(f"Too many aliases: at most {MAX_ALIASES} per request.")
    for definition in document.definitions:
        if isinstance(definition, ast.OperationDefinition):
            walk = _Walk(fragments=fragments, allow_introspection=allow_introspection)
            _walk(walk, _selections(definition), 0, ())
