"""Authorisation building blocks, designed so that a missing check fails closed.

- ``allow(...)``: the default resolver of every object type. Only the listed attributes may be
  read implicitly; any other field must have an explicit ``resolve_<field>`` method, so a model
  attribute such as ``Lab.solution`` or ``Task.accepted_answers`` can never leak by name.
- ``public`` / ``staff_only``: every root ``Query`` resolver and every ``Control`` resolver carries
  one of them (a test walks the schema to check this). ``staff_only`` returns None for non-staff.
- ``CtfMutation``: the base of every mutation. Subclasses must declare ``permission`` (PUBLIC,
  TEAM, STAFF or TEAM_OR_STAFF); the check runs before ``perform`` and failures are returned in the payload.
  Unexpected exceptions become ``server_error`` without internals.
"""

import functools
import logging
from collections.abc import Callable
from typing import Any

import graphene
from graphene.types.resolver import dict_or_attr_resolver

from ctf.graphql.context import RequestContext
from ctf.services.results import Result

logger = logging.getLogger("ctf.graphql")

PUBLIC = "public"
TEAM = "team"
STAFF = "staff"
TEAM_OR_STAFF = "team_or_staff"
PERMISSIONS = (PUBLIC, TEAM, STAFF, TEAM_OR_STAFF)


class MissingResolverError(Exception):
    """A field without an explicit resolver was not in its type's allow list."""


def allow(*names: str) -> Callable:
    """Default resolver that only reads the listed (snake_case) attributes of the root object."""
    allowed = frozenset(names)

    def resolver(attname: str, default_value: Any, root: Any, info: Any, **args: Any) -> Any:
        if attname not in allowed:
            raise MissingResolverError(f"{info.parent_type.name}.{info.field_name} has no resolver")
        return dict_or_attr_resolver(attname, default_value, root, info, **args)

    resolver.allowed = allowed
    return resolver


def ctx(info: Any) -> RequestContext:
    """The request context of a resolver."""
    return info.context.ctf


def _mark(fn: Callable, permission: str) -> Callable:
    fn.ctf_permission = permission
    return fn


def public(fn: Callable) -> Callable:
    """Mark a resolver as open to everybody (it must filter what it returns itself)."""
    return _mark(fn, PUBLIC)


def staff_only(fn: Callable) -> Callable:
    """Resolve only for staff; return None for everybody else."""

    @functools.wraps(fn)
    def wrapper(root: Any, info: Any, **kwargs: Any) -> Any:
        if not ctx(info).is_staff:
            return None
        return fn(root, info, **kwargs)

    return _mark(wrapper, STAFF)


_DENIED = {
    TEAM: ("no_team", "Join a team first."),
    STAFF: ("not_staff", "Only the facilitator can do this."),
}


class CtfMutation(graphene.Mutation):
    """Base of every mutation: permission check, payload errors, no leaked exceptions.

    Subclasses set ``permission`` and ``Output`` and implement ``perform(cls, c, **arguments)``
    returning a ``Result`` (or a subclass) whose fields map onto the payload.
    """

    class Meta:
        abstract = True

    permission: str = ""

    @classmethod
    def __init_subclass_with_meta__(cls, **options: Any) -> None:
        """Refuse to build a mutation without a declared permission."""
        if cls.permission not in PERMISSIONS:
            raise TypeError(f"{cls.__name__} must set permission to one of {PERMISSIONS}")
        super().__init_subclass_with_meta__(**options)

    @classmethod
    def mutate(cls, root: Any, info: Any, **kwargs: Any) -> Any:
        """Check the permission, run ``perform`` and reset the request caches."""
        c = ctx(info)
        try:
            if cls.permission == STAFF and not c.is_staff:
                return Result.failure(*_DENIED[STAFF])
            if cls.permission == TEAM and c.team is None:
                return Result.failure(*_DENIED[TEAM])
            if cls.permission == TEAM_OR_STAFF and c.team is None and not c.is_staff:
                return Result.failure(*_DENIED[TEAM])
            return cls.perform(c, **kwargs)
        except Exception:
            logger.exception("Mutation %s failed", cls.__name__)
            return Result.failure("server_error", "Something went wrong; try again.")
        finally:
            c.reset()

    @classmethod
    def perform(cls, c: RequestContext, **kwargs: Any) -> Result:
        """Do the work; implemented by subclasses."""
        raise NotImplementedError
