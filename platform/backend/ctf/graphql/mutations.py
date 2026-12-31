"""GraphQL mutations. Each one subclasses ``CtfMutation`` and declares its permission.

Arguments are hostile: lengths are capped, ids are parsed by the services, and nothing from the
client is used as a model field name, a path or a spawner argument without a lookup first.
"""

import logging
from datetime import datetime

import graphene
from django.conf import settings

from ctf.graphql.context import RequestContext
from ctf.graphql.permissions import PUBLIC, STAFF, TEAM, TEAM_OR_STAFF, CtfMutation, allow, ctx
from ctf.graphql.types import EventAction, EventType, InstanceType, LabType, TeamType
from ctf.models import Lab
from ctf.services import catalog, hints, instances, ratelimit, solutions, submissions, teams, wrong_answers
from ctf.services import event as event_service
from ctf.services.ratelimit import Limit
from ctf.services.results import Result
from ctf.services.submissions import AnswerResult
from ctf.services.teams import TeamResult

logger = logging.getLogger("ctf.graphql")

MAX_ANSWER_INPUT = 1000
MAX_CODE_INPUT = 64
MAX_NAME_INPUT = 200
MAX_SLUG_INPUT = 64
MAX_ID_INPUT = 20

# ---- payloads ----


class BasicPayload(graphene.ObjectType):
    """Outcome of an action (root: ``Result``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message")

    ok = graphene.Boolean(required=True)
    error = graphene.String(description="Machine code, for example not_staff, no_team, event_not_running.")
    message = graphene.String()


class TeamPayload(graphene.ObjectType):
    """Outcome of creating or joining a team (root: ``TeamResult``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message", "team")

    ok = graphene.Boolean(required=True)
    error = graphene.String()
    message = graphene.String()
    team = graphene.Field(TeamType)


class AnswerPayload(graphene.ObjectType):
    """Outcome of an answer (root: ``AnswerResult``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message", "correct", "points_awarded", "cooldown_seconds")

    ok = graphene.Boolean(required=True)
    error = graphene.String(
        description=(
            "rate_limited, locked, already_done, no_attempts_left, event_not_running, no_team, unknown_task, bad_request"
        )
    )
    message = graphene.String()
    correct = graphene.Boolean()
    points_awarded = graphene.Int()
    cooldown_seconds = graphene.Int()
    lab = graphene.Field(LabType, description="The lab after this answer, for refreshing the page.")

    @staticmethod
    def resolve_lab(root: Result, info) -> Lab | None:
        task = getattr(root, "task", None)
        if task is None:
            return None
        return ctx(info).visible_lab_by_id(task.stage.lab_id)


class HintPayload(graphene.ObjectType):
    """Outcome of taking a hint (root: ``HintResult``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message", "hint")

    ok = graphene.Boolean(required=True)
    error = graphene.String()
    message = graphene.String()
    hint = graphene.String()


class RunningLabType(graphene.ObjectType):
    """A lab the team has a running instance of (root: ``instances.RunningLab``)."""

    class Meta:
        name = "RunningLab"
        default_resolver = allow("lab_slug", "lab_title")

    lab_slug = graphene.String(required=True)
    lab_title = graphene.String(required=True)


class InstancePayload(graphene.ObjectType):
    """Outcome of an instance action (root: ``InstanceResult``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message", "instance", "running")

    ok = graphene.Boolean(required=True)
    error = graphene.String(
        description="instance_limit, cooldown, event_not_running, no_team, lab_disabled, spawner_error, not_running"
    )
    message = graphene.String()
    instance = graphene.Field(InstanceType)
    running = graphene.List(
        graphene.NonNull(RunningLabType),
        description="With instance_limit: the team's running labs, most recently started first.",
    )


class EventPayload(graphene.ObjectType):
    """Outcome of an event action (root: ``EventResult``)."""

    class Meta:
        default_resolver = allow("ok", "error", "message", "event")

    ok = graphene.Boolean(required=True)
    error = graphene.String()
    message = graphene.String()
    event = graphene.Field(EventType)


# Contract codes (docs/contracts.md, "Team names") for the service layer's codes.
_TEAM_CODES = {"invalid_name": "bad_name", "invalid_code": "bad_code"}


def _team_result(result: TeamResult) -> TeamResult:
    """Rename service error codes to the contract's TeamPayload codes."""
    if result.ok or result.error not in _TEAM_CODES:
        return result
    return TeamResult.failure(_TEAM_CODES[result.error], result.message)


def _too_long(value: object, limit: int) -> bool:
    return not isinstance(value, str) or len(value) > limit


def _limit(name: str) -> Limit:
    count, seconds = settings.CTF_RATE_LIMITS[name]
    return Limit(scope=name, count=count, seconds=seconds)


def _rate_limited(c: RequestContext, session_limit: str, ip_limit: str) -> int:
    """Seconds to wait for the session or the client address; 0 when allowed."""
    return max(
        ratelimit.retry_after(_limit(session_limit), c.session_key()),
        ratelimit.retry_after(_limit(ip_limit), c.ip),
    )


def _hit(c: RequestContext, session_limit: str, ip_limit: str) -> None:
    ratelimit.hit(_limit(session_limit), c.session_key())
    ratelimit.hit(_limit(ip_limit), c.ip)


# ---- teams ----


class CreateTeam(CtfMutation):
    """Create a team and join it."""

    permission = PUBLIC

    class Arguments:
        name = graphene.String(required=True)

    Output = TeamPayload

    @classmethod
    def perform(cls, c: RequestContext, name: str) -> TeamResult:
        if c.team is not None:
            return TeamResult.failure("already_in_team", "Leave your current team first.")
        if _too_long(name, MAX_NAME_INPUT):
            return TeamResult.failure("bad_name", "Team names have 1 to 40 printable characters.")
        wait = _rate_limited(c, "create_session", "create_ip")
        if wait:
            return TeamResult.failure("rate_limited", f"Too many teams created; wait {wait} seconds.")
        result = _team_result(teams.create_team(name))
        if result.ok:
            _hit(c, "create_session", "create_ip")
            c.login_team(result.team)
        return result


class JoinTeam(CtfMutation):
    """Join a team with its code. Failed guesses are rate-limited per session and per address."""

    permission = PUBLIC

    class Arguments:
        code = graphene.String(required=True)

    Output = TeamPayload

    @classmethod
    def perform(cls, c: RequestContext, code: str) -> TeamResult:
        if c.team is not None:
            return TeamResult.failure("already_in_team", "Leave your current team first.")
        wait = _rate_limited(c, "join_session", "join_ip")
        if wait:
            return TeamResult.failure("rate_limited", f"Too many wrong codes; wait {wait} seconds.")
        result = _team_result(
            TeamResult.failure("invalid_code", "No team has that join code.")
            if _too_long(code, MAX_CODE_INPUT)
            else teams.join_team(code)
        )
        if not result.ok:
            _hit(c, "join_session", "join_ip")
            logger.info("Failed join code attempt from %s", c.ip)
            return result
        c.login_team(result.team)
        return result


class LeaveTeam(CtfMutation):
    """Leave the team (this browser only; the team and its points stay)."""

    permission = TEAM
    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext) -> Result:
        c.logout_team()
        return Result.success("You left the team.")


# ---- answers and hints ----


class SubmitAnswer(CtfMutation):
    """Answer a guiding question or submit a flag."""

    permission = TEAM

    class Arguments:
        task_id = graphene.ID(required=True)
        answer = graphene.String(required=True)

    Output = AnswerPayload

    @classmethod
    def perform(cls, c: RequestContext, task_id: str, answer: str) -> AnswerResult:
        if _too_long(task_id, MAX_ID_INPUT) or _too_long(answer, MAX_ANSWER_INPUT):
            return AnswerResult.failure("bad_request", "The answer is too long.")
        return submissions.submit_answer(c.team, task_id, answer)


class SubmitFix(CtfMutation):
    """Answer a fix question by choosing one option (one attempt)."""

    permission = TEAM

    class Arguments:
        task_id = graphene.ID(required=True)
        option_id = graphene.ID(required=True, description="A FixOption id.")

    Output = AnswerPayload

    @classmethod
    def perform(cls, c: RequestContext, task_id: str, option_id: str) -> AnswerResult:
        if _too_long(task_id, MAX_ID_INPUT) or _too_long(option_id, MAX_ID_INPUT):
            return AnswerResult.failure("bad_request", "Invalid id.")
        return submissions.submit_fix(c.team, task_id, option_id)


class TakeTaskHint(CtfMutation):
    """Take the hint of one task (costs 10 points once)."""

    permission = TEAM

    class Arguments:
        task_id = graphene.ID(required=True)

    Output = HintPayload

    @classmethod
    def perform(cls, c: RequestContext, task_id: str) -> Result:
        task = None if _too_long(task_id, MAX_SLUG_INPUT) else hints.find_task(task_id)
        if task is None or c.visible_lab(task.stage.lab.slug) is None:
            return hints.HintResult.failure("unknown_task", "This task does not exist.")
        return hints.take_task_hint(c.team, task)


class TakeHint(CtfMutation):
    """Take the hint of a stage (costs 10 points once)."""

    permission = TEAM

    class Arguments:
        lab_slug = graphene.String(required=True)
        stage_key = graphene.String(required=True)

    Output = HintPayload

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str, stage_key: str) -> Result:
        if _too_long(lab_slug, MAX_SLUG_INPUT) or _too_long(stage_key, MAX_SLUG_INPUT):
            return hints.HintResult.failure("unknown_stage", "This stage does not exist.")
        if c.visible_lab(lab_slug) is None:
            return hints.HintResult.failure("unknown_stage", "This stage does not exist.")
        return hints.take_hint(c.team, lab_slug, stage_key)


class OpenSolution(CtfMutation):
    """Open a lab's solution for the team: the lab is worth 0 points to it from then on."""

    permission = TEAM

    class Arguments:
        lab_slug = graphene.String(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str) -> Result:
        return solutions.open_solution(c.team, c.visible_lab(lab_slug))


# ---- instances ----


class _InstanceMutation(CtfMutation):
    """On the team's instance, or on a test instance for a facilitator without a team."""

    class Meta:
        abstract = True

    permission = TEAM_OR_STAFF

    class Arguments:
        lab_slug = graphene.String(required=True)

    Output = InstancePayload


class StartInstance(_InstanceMutation):
    """Start the team's instance of a lab."""

    permission = TEAM_OR_STAFF

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str) -> Result:
        return instances.start_instance(c.instance_owner, lab_slug, c.public_host)


class ExtendInstance(_InstanceMutation):
    """Add 10 minutes to the team's instance."""

    permission = TEAM_OR_STAFF

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str) -> Result:
        return instances.extend_instance(c.instance_owner, lab_slug, c.public_host)


class RestartInstance(_InstanceMutation):
    """Replace the team's instance with a fresh one (10-second cooldown)."""

    permission = TEAM_OR_STAFF

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str) -> Result:
        return instances.restart_instance(c.instance_owner, lab_slug, c.public_host)


class StopInstance(_InstanceMutation):
    """Stop the team's instance of a lab."""

    permission = TEAM_OR_STAFF

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str) -> Result:
        return instances.stop_instance(c.instance_owner, lab_slug)


# ---- facilitator ----


class EventActionMutation(CtfMutation):
    """Start, schedule, unschedule, extend, pause, resume, end or reset the session, or drop its time limit."""

    permission = STAFF

    class Arguments:
        action = EventAction(required=True)
        duration_minutes = graphene.Int()
        start_at = graphene.DateTime(description="SCHEDULE only: when the session starts by itself.")

    Output = EventPayload

    @classmethod
    def perform(
        cls,
        c: RequestContext,
        action: str,
        duration_minutes: int | None = None,
        start_at: datetime | None = None,
    ) -> Result:
        return event_service.event_action(str(action), duration_minutes, start_at)


class SetLabEnabled(CtfMutation):
    """Switch a lab on or off."""

    permission = STAFF

    class Arguments:
        slug = graphene.String(required=True)
        enabled = graphene.Boolean(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, slug: str, enabled: bool) -> Result:
        return catalog.set_lab_enabled(slug, enabled)


class ApplyLabPreset(CtfMutation):
    """Switch every lab on or off: preset all or none."""

    permission = STAFF

    class Arguments:
        preset = graphene.String(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, preset: str) -> Result:
        return catalog.apply_lab_preset(preset)


class SetSolutionRevealed(CtfMutation):
    """Reveal or hide a lab's solution."""

    permission = STAFF

    class Arguments:
        slug = graphene.String(required=True)
        revealed = graphene.Boolean(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, slug: str, revealed: bool) -> Result:
        return catalog.set_solution_revealed(slug, revealed)


class SetSolutionsOnDemand(CtfMutation):
    """Let teams open a lab's solution themselves, for all the points of that lab."""

    permission = STAFF

    class Arguments:
        enabled = graphene.Boolean(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, enabled: bool) -> Result:
        return event_service.set_solutions_on_demand(enabled)


class SetMaxInstances(CtfMutation):
    """Set how many instances one team may run at once."""

    permission = STAFF

    class Arguments:
        count = graphene.Int(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, count: int) -> Result:
        return event_service.set_max_instances(count)


class SetLeaderboardFreeze(CtfMutation):
    """Set when the public leaderboard freezes, as a share of the session time."""

    permission = STAFF

    class Arguments:
        percent = graphene.Int()

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, percent: int | None = None) -> Result:
        return event_service.set_leaderboard_freeze(percent)


class SetDefaultLifetime(CtfMutation):
    """Set the default instance lifetime (for labs without their own)."""

    permission = STAFF

    class Arguments:
        minutes = graphene.Int(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, minutes: int) -> Result:
        return event_service.set_default_lifetime(minutes)


class DeleteTeam(CtfMutation):
    """Delete a team and stop its instances."""

    permission = STAFF

    class Arguments:
        team_id = graphene.Int(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, team_id: int) -> Result:
        if teams.get_team(team_id) is None:
            return Result.failure("unknown_team", "No such team.")
        stopped = instances.stop_all_team_instances(team_id)
        result = teams.delete_team(team_id)
        if result.ok and not stopped:
            return Result.success("Team deleted; its instances could not be stopped now and will expire.")
        return result


class AcceptAnswer(CtfMutation):
    """Add an answer to a question's accepted answers and regrade earlier attempts."""

    permission = STAFF

    class Arguments:
        task_id = graphene.ID(required=True)
        answer = graphene.String(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, task_id: str, answer: str) -> Result:
        if _too_long(task_id, MAX_ID_INPUT) or _too_long(answer, MAX_ANSWER_INPUT):
            return Result.failure("bad_request", "The answer is too long.")
        return wrong_answers.accept_answer(task_id, answer)


class StopTeamInstance(CtfMutation):
    """Stop one team's instance of a lab."""

    permission = STAFF

    class Arguments:
        lab_slug = graphene.String(required=True)
        team_id = graphene.Int(required=True)

    Output = BasicPayload

    @classmethod
    def perform(cls, c: RequestContext, lab_slug: str, team_id: int) -> Result:
        return instances.stop_team_instance(lab_slug, team_id)
