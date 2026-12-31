"""GraphQL object types (platform/schema.graphql).

Every type uses ``allow(...)`` as its default resolver: plain attributes are listed there, and
every field whose value depends on who is asking has an explicit resolver. Visibility rules:

- ``Team.joinCode``: only for the viewer's own team.
- ``Lab.solution`` and ``Lab.takeaway``: staff, or after the facilitator revealed the solution or
  the team opened it.
- ``Stage.hint`` and ``Task.hint``: after the team took it (staff always).
- ``Task.options``: FIX tasks only, null while locked (staff always see them).
- ``FixOption.why`` / ``correct`` and ``Task.explanation``: after the team answered (staff always).
- A task never exposes its accepted answers (there is no field for them).
- ``Lab.commits`` / ``Lab.advisories``: whoever may see the lab (it is checked before it is returned).
"""

from dataclasses import dataclass
from datetime import datetime

import graphene

from ctf.graphql.permissions import allow, ctx, staff_only
from ctf.models import Event as EventModel
from ctf.models import FixOption, Lab, Stage, Task, Team
from ctf.services import answers, labs_loader, scoring, solutions, spawner_client, submissions, wrong_answers
from ctf.services import event as event_service
from ctf.services import instances as instance_service

# ---- enums ----


class EventState(graphene.Enum):
    """Session state."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    ENDED = "ENDED"


class LabFormat(graphene.Enum):
    """Guided (one flag) or chained (several stages)."""

    GUIDED = "GUIDED"
    CHAINED = "CHAINED"


class TaskKind(graphene.Enum):
    """What a task asks for."""

    QUESTION = "QUESTION"
    FLAG = "FLAG"
    FIX = "FIX"


class InstanceState(graphene.Enum):
    """State of a team's lab instance."""

    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"


class AdvisorySeverity(graphene.Enum):
    """Severity of a lab advisory."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class EventAction(graphene.Enum):
    """Facilitator actions on the session."""

    START = "START"
    SCHEDULE = "SCHEDULE"
    UNSCHEDULE = "UNSCHEDULE"
    EXTEND = "EXTEND"
    NO_LIMIT = "NO_LIMIT"
    PAUSE = "PAUSE"
    RESUME = "RESUME"
    END = "END"
    RESET = "RESET"


# ---- viewer, team, event ----


class TeamType(graphene.ObjectType):
    """A team (root: ``Team`` model)."""

    class Meta:
        name = "Team"
        default_resolver = allow("name")

    id = graphene.Int(required=True)
    name = graphene.String(required=True)
    join_code = graphene.String(description="Only returned for the viewer's own team.")
    score = graphene.Int(required=True)
    rank = graphene.Int()

    @staticmethod
    def resolve_id(root: Team, info) -> int:
        return root.pk

    @staticmethod
    def resolve_join_code(root: Team, info) -> str | None:
        return root.join_code if ctx(info).team_id == root.pk else None

    @staticmethod
    def resolve_score(root: Team, info) -> int:
        # A team always sees its own points; its rank would tell how the others are doing.
        c = ctx(info)
        row = (c.live_rows if c.team_id == root.pk else c.leaderboard_rows).get(root.pk)
        return row.score if row else 0

    @staticmethod
    def resolve_rank(root: Team, info) -> int | None:
        row = ctx(info).leaderboard_rows.get(root.pk)
        return row.rank if row else None


class Viewer(graphene.ObjectType):
    """Who is asking (root: the request context)."""

    class Meta:
        default_resolver = allow()

    team = graphene.Field(TeamType)
    is_staff = graphene.Boolean(required=True)

    @staticmethod
    def resolve_team(root, info) -> Team | None:
        return ctx(info).team

    @staticmethod
    def resolve_is_staff(root, info) -> bool:
        return ctx(info).is_staff


class EventType(graphene.ObjectType):
    """The session (root: ``Event`` model)."""

    class Meta:
        name = "Event"
        default_resolver = allow()

    state = graphene.Field(EventState, required=True)
    ends_at = graphene.DateTime(description="Null while paused; clients use remainingSeconds.")
    remaining_seconds = graphene.Int()
    starts_at = graphene.DateTime(description="Scheduled start; null unless the session is pending with one.")
    starts_in_seconds = graphene.Int(description="Seconds until the scheduled start; null when none.")
    frozen = graphene.Boolean(
        required=True, description="True while the leaderboard is frozen: near the end of the session, and after it."
    )
    freezes_in_seconds = graphene.Int(description="Seconds until the leaderboard freezes; null when none is ahead.")
    registered_teams = graphene.Int(required=True)

    @staticmethod
    def resolve_state(root: EventModel, info) -> str:
        return root.state.upper()

    @staticmethod
    def resolve_ends_at(root: EventModel, info) -> datetime | None:
        return root.ends_at if root.state == EventModel.State.RUNNING else None

    @staticmethod
    def resolve_remaining_seconds(root: EventModel, info) -> int | None:
        return event_service.remaining_seconds(root)

    @staticmethod
    def resolve_starts_at(root: EventModel, info) -> datetime | None:
        return root.scheduled_start_at if root.state == EventModel.State.PENDING else None

    @staticmethod
    def resolve_starts_in_seconds(root: EventModel, info) -> int | None:
        return event_service.starts_in_seconds(root)

    @staticmethod
    def resolve_frozen(root: EventModel, info) -> bool:
        return event_service.is_frozen(root)

    @staticmethod
    def resolve_freezes_in_seconds(root: EventModel, info) -> int | None:
        return event_service.freezes_in_seconds(root)

    @staticmethod
    def resolve_registered_teams(root: EventModel, info) -> int:
        return Team.objects.count()


# ---- labs ----


class SourceFileType(graphene.ObjectType):
    """A file of the source browser (root: ``labs_loader.SourceFile``)."""

    class Meta:
        name = "SourceFile"
        default_resolver = allow("path", "content", "language")

    path = graphene.String(required=True)
    content = graphene.String(required=True)
    language = graphene.String(required=True)


class CommitType(graphene.ObjectType):
    """A commit of a lab's repository history (root: a ``labs_loader.CommitSpec`` dict)."""

    class Meta:
        name = "Commit"
        default_resolver = allow("hash", "author", "message", "diff")

    hash = graphene.String(required=True, description="7 to 40 hex characters.")
    author = graphene.String(required=True, description='For example "Dana Reyes <dana@shop.test>".')
    date = graphene.DateTime(required=True)
    message = graphene.String(required=True)
    diff = graphene.String(required=True, description="Unified diff.")

    @staticmethod
    def resolve_date(root: dict, info) -> datetime:
        return datetime.fromisoformat(root["date"])


class AdvisoryType(graphene.ObjectType):
    """A security advisory shipped with a lab (root: a ``labs_loader.AdvisorySpec`` dict)."""

    class Meta:
        name = "Advisory"
        default_resolver = allow("id", "package", "affected", "fixed", "title", "published", "body")

    id = graphene.String(required=True, description='For example "ACME-2026-0007".')
    package = graphene.String(required=True)
    severity = graphene.Field(AdvisorySeverity, required=True)
    affected = graphene.String(required=True, description='Affected versions, for example "<1.4.2".')
    fixed = graphene.String(required=True, description="First fixed version.")
    title = graphene.String(required=True)
    published = graphene.String(required=True, description="ISO date, YYYY-MM-DD.")
    body = graphene.String(required=True, description="Markdown.")

    @staticmethod
    def resolve_severity(root: dict, info) -> str:
        return root["severity"].upper()


class InstanceType(graphene.ObjectType):
    """The team's instance of a lab (root: ``instances.InstanceView``)."""

    class Meta:
        name = "Instance"
        default_resolver = allow("url", "port", "expires_at", "remaining_seconds")

    state = graphene.Field(InstanceState, required=True)
    url = graphene.String()
    port = graphene.Int()
    expires_at = graphene.DateTime()
    remaining_seconds = graphene.Int()

    @staticmethod
    def resolve_state(root: instance_service.InstanceView, info) -> str:
        return root.state.upper()


@dataclass(frozen=True)
class OptionView:
    """A fix option as one team sees it."""

    option: FixOption
    revealed: bool
    chosen: bool


class FixOptionType(graphene.ObjectType):
    """One diff of a fix question (root: ``OptionView``)."""

    class Meta:
        name = "FixOption"
        default_resolver = allow("chosen")

    id = graphene.ID(required=True)
    diff = graphene.String(required=True)
    why = graphene.String(description="Shown after the team has answered.")
    correct = graphene.Boolean(description="Shown after the team has answered.")
    chosen = graphene.Boolean(required=True)

    @staticmethod
    def resolve_id(root: OptionView, info) -> str:
        return str(root.option.pk)

    @staticmethod
    def resolve_diff(root: OptionView, info) -> str:
        return root.option.diff

    @staticmethod
    def resolve_why(root: OptionView, info) -> str | None:
        return root.option.why if root.revealed else None

    @staticmethod
    def resolve_correct(root: OptionView, info) -> bool | None:
        return root.option.correct if root.revealed else None


class TaskType(graphene.ObjectType):
    """A task of a stage (root: ``Task`` model). Accepted answers are never exposed."""

    class Meta:
        name = "Task"
        default_resolver = allow()

    id = graphene.ID(required=True)
    kind = graphene.Field(TaskKind, required=True)
    prompt = graphene.String(required=True)
    format_hint = graphene.String()
    points = graphene.Int(required=True)
    done = graphene.Boolean(required=True)
    locked = graphene.Boolean(required=True)
    options = graphene.List(graphene.NonNull(FixOptionType))
    can_attempt = graphene.Boolean(required=True)
    cooldown_seconds = graphene.Int(required=True)
    attempts_left = graphene.Int(description="QUESTION only: wrong answers the team may still give; null otherwise.")
    my_answer = graphene.String(description="The answer the viewer's team gave, once the task is done; null otherwise.")
    explanation = graphene.String()
    answer_mask = graphene.String(
        description="Shape of the expected answer with letters and digits as *, for the input placeholder."
    )
    has_hint = graphene.Boolean(required=True, description="True when this task has a hint to take.")
    hint_taken = graphene.Boolean(required=True)
    hint = graphene.String(description="Null until the team takes the hint.")
    hint_cost = graphene.Int(required=True)

    @staticmethod
    def resolve_answer_mask(root: Task, info) -> str | None:
        return answers.answer_mask(root)

    @staticmethod
    def resolve_has_hint(root: Task, info) -> bool:
        return bool(root.hint)

    @staticmethod
    def resolve_hint_taken(root: Task, info) -> bool:
        return root.pk in ctx(info).hint_task_ids

    @staticmethod
    def resolve_hint(root: Task, info) -> str | None:
        c = ctx(info)
        if root.hint and (root.pk in c.hint_task_ids or c.is_staff):
            return root.hint
        return None

    @staticmethod
    def resolve_hint_cost(root: Task, info) -> int:
        c = ctx(info)
        # Once the team opened the solution, a hint it has not taken costs nothing.
        free = c.worthless(root) and root.id not in c.hint_task_ids
        return 0 if free else scoring.hint_cost(root.kind)

    @staticmethod
    def resolve_id(root: Task, info) -> str:
        return str(root.pk)

    @staticmethod
    def resolve_kind(root: Task, info) -> str:
        return root.kind.upper()

    @staticmethod
    def resolve_prompt(root: Task, info) -> str:
        # The implicit flag task has no text of its own; the frontend supplies it.
        return "" if root.kind == Task.Kind.FLAG else root.prompt

    @staticmethod
    def resolve_format_hint(root: Task, info) -> str | None:
        if root.kind == Task.Kind.FLAG:
            return None
        return root.format_hint or None

    @staticmethod
    def resolve_points(root: Task, info) -> int:
        c = ctx(info)
        return 0 if c.worthless(root) else scoring.task_points(root.kind, c.scores.get(root.stage_id))

    @staticmethod
    def resolve_done(root: Task, info) -> bool:
        return ctx(info).task_status(root).done

    @staticmethod
    def resolve_locked(root: Task, info) -> bool:
        return ctx(info).task_status(root).locked

    @staticmethod
    def resolve_can_attempt(root: Task, info) -> bool:
        return ctx(info).task_status(root).can_attempt

    @staticmethod
    def resolve_my_answer(root: Task, info) -> str | None:
        return ctx(info).task_status(root).answer

    @staticmethod
    def resolve_attempts_left(root: Task, info) -> int | None:
        return ctx(info).task_status(root).attempts_left

    @staticmethod
    def resolve_cooldown_seconds(root: Task, info) -> int:
        return ctx(info).task_status(root).cooldown_seconds

    @staticmethod
    def resolve_options(root: Task, info) -> list[OptionView] | None:
        if root.kind != Task.Kind.FIX:
            return None
        c = ctx(info)
        status = c.task_status(root)
        if status.locked and not c.is_staff:
            return None
        revealed = status.answered or c.is_staff
        return [
            OptionView(option=option, revealed=revealed, chosen=option.pk == status.chosen_option_id)
            for option in submissions.fix_options_for_team(root, c.team_id)
        ]

    @staticmethod
    def resolve_explanation(root: Task, info) -> str | None:
        if root.kind != Task.Kind.FIX:
            return None
        c = ctx(info)
        if not (c.task_status(root).answered or c.is_staff):
            return None
        return root.explanation or None


class SolverType(graphene.ObjectType):
    """A team that captured a stage's flag (root: ``scoring.Solver``)."""

    class Meta:
        name = "Solver"
        default_resolver = allow("team_id", "team_name", "solved_at")

    team_id = graphene.Int(required=True)
    team_name = graphene.String(required=True)
    solved_at = graphene.DateTime(required=True)
    is_viewer = graphene.Boolean(required=True)

    @staticmethod
    def resolve_is_viewer(root: scoring.Solver, info) -> bool:
        return root.team_id == ctx(info).team_id


class StageType(graphene.ObjectType):
    """A stage of a lab (root: ``Stage`` model)."""

    class Meta:
        name = "Stage"
        default_resolver = allow("key", "title")

    key = graphene.String(required=True)
    title = graphene.String(required=True)
    value = graphene.Int(required=True)
    solves = graphene.Int(required=True)
    solvers = graphene.List(
        graphene.NonNull(SolverType),
        required=True,
        description="Teams that finished every task of the stage, first one first.",
    )
    flag_captured = graphene.Boolean(required=True)
    hint_taken = graphene.Boolean(required=True)
    hint = graphene.String(description="Null until the team takes the hint.")
    hint_cost = graphene.Int(required=True)
    tasks = graphene.List(graphene.NonNull(TaskType), required=True)

    @staticmethod
    def resolve_value(root: Stage, info) -> int:
        score = ctx(info).scores.get(root.pk)
        return score.value if score else scoring.MAX_VALUE

    @staticmethod
    def resolve_solves(root: Stage, info) -> int:
        # Same teams as ``solvers``: a solve means every task of the stage is done.
        return len(ctx(info).solvers.get(root.pk, []))

    @staticmethod
    def resolve_solvers(root: Stage, info) -> list[scoring.Solver]:
        return ctx(info).solvers.get(root.pk, [])

    @staticmethod
    def resolve_flag_captured(root: Stage, info) -> bool:
        return root.pk in ctx(info).captured_stage_ids

    @staticmethod
    def resolve_hint_taken(root: Stage, info) -> bool:
        return root.pk in ctx(info).hint_stage_ids

    @staticmethod
    def resolve_hint(root: Stage, info) -> str | None:
        c = ctx(info)
        if root.pk in c.hint_stage_ids or c.is_staff:
            return root.hint
        return None

    @staticmethod
    def resolve_hint_cost(root: Stage, info) -> int:
        return scoring.HINT_COST

    @staticmethod
    def resolve_tasks(root: Stage, info) -> list[Task]:
        return list(root.tasks.all())


@dataclass(frozen=True)
class SolutionAnswerView:
    """The answer to one guiding question, for the revealed solution."""

    stage_title: str
    prompt: str
    answer: str


@dataclass(frozen=True)
class SolutionFixView:
    """The correct option of one fix question, for the revealed solution."""

    stage_title: str
    prompt: str
    diff: str
    why: str
    explanation: str


class SolutionAnswerType(graphene.ObjectType):
    """Answer to a guiding question (root: ``SolutionAnswerView``)."""

    class Meta:
        name = "SolutionAnswer"
        default_resolver = allow("stage_title", "prompt", "answer")

    stage_title = graphene.String(required=True)
    prompt = graphene.String(required=True)
    answer = graphene.String(required=True)


class SolutionFixType(graphene.ObjectType):
    """The correct fix of a fix question (root: ``SolutionFixView``)."""

    class Meta:
        name = "SolutionFix"
        default_resolver = allow("stage_title", "prompt", "diff", "why", "explanation")

    stage_title = graphene.String(required=True)
    prompt = graphene.String(required=True)
    diff = graphene.String(required=True)
    why = graphene.String(required=True)
    explanation = graphene.String(required=True)


class LabType(graphene.ObjectType):
    """A lab (root: ``Lab`` model, already checked as visible to the viewer)."""

    class Meta:
        name = "Lab"
        default_resolver = allow("slug", "number", "title", "category", "difficulty", "enabled", "description")

    slug = graphene.String(required=True)
    number = graphene.Int(required=True)
    title = graphene.String(required=True)
    category = graphene.String(required=True)
    tag = graphene.String(required=True)
    difficulty = graphene.String(required=True, description="easy | medium | hard | insane")
    format = graphene.Field(LabFormat, required=True)
    enabled = graphene.Boolean(required=True)
    lifetime_minutes = graphene.Int(required=True)
    description = graphene.String(required=True, description="Markdown.")
    stages = graphene.List(graphene.NonNull(StageType), required=True)
    source_files = graphene.List(graphene.NonNull(SourceFileType), required=True)
    instance = graphene.Field(
        InstanceType,
        required=True,
        description="The viewer's team instance (a facilitator without a team: the test instance); state STOPPED when none is running.",
    )
    solution = graphene.String(description="Markdown; null until the facilitator reveals it or the team opens it.")
    takeaway = graphene.String(description="Markdown: lessons learned. Revealed with the solution; null until then.")
    solution_answers = graphene.List(
        graphene.NonNull(SolutionAnswerType),
        description="The answer to each guiding question. Revealed with the solution; null until then.",
    )
    solution_fixes = graphene.List(
        graphene.NonNull(SolutionFixType),
        description="The correct option of each fix question. Revealed with the solution; null until then.",
    )
    can_open_solution = graphene.Boolean(
        required=True,
        description="The viewer's team may open the solution now, and then earns no more points on this lab.",
    )
    solution_opened = graphene.Boolean(
        required=True, description="The viewer's team opened the solution: it earns no more points on this lab."
    )
    team_points = graphene.Int(required=True, description="Points the viewer's team currently holds on this lab.")
    total_points = graphene.Int(
        required=True, description="Points of the whole lab: questions, flags and fixes of every stage."
    )
    solvers = graphene.List(
        graphene.NonNull(SolverType),
        required=True,
        description="Teams that solved the whole lab (every stage), first one first.",
    )
    tasks_done = graphene.Int(required=True)
    tasks_total = graphene.Int(required=True)
    tasks_closed = graphene.Int(
        required=True,
        description="Tasks the team can no longer answer and did not get right (question out of attempts, wrong fix).",
    )
    commits = graphene.List(
        graphene.NonNull(CommitType),
        required=True,
        description="Repository history for the commit viewer, newest first.",
    )
    advisories = graphene.List(
        graphene.NonNull(AdvisoryType), required=True, description="Security advisories for the advisory viewer."
    )

    @staticmethod
    def resolve_tag(root: Lab, info) -> str:
        # The tag names the bug class, so a team only sees it once it has captured every flag
        # of the lab. Staff always see it.
        c = ctx(info)
        if c.is_staff:
            return root.tag
        stage_ids = {stage.pk for stage in root.stages.all()}
        return root.tag if stage_ids and stage_ids <= c.captured_stage_ids else ""

    @staticmethod
    def resolve_format(root: Lab, info) -> str:
        return root.format.upper()

    @staticmethod
    def resolve_commits(root: Lab, info) -> list[dict]:
        # The lab itself was already checked as visible to the viewer (Query.labs / Query.lab).
        return list(root.commits or [])

    @staticmethod
    def resolve_advisories(root: Lab, info) -> list[dict]:
        return list(root.advisories or [])

    @staticmethod
    def resolve_lifetime_minutes(root: Lab, info) -> int:
        return ctx(info).lifetime_minutes(root)

    @staticmethod
    def resolve_stages(root: Lab, info) -> list[Stage]:
        return list(root.stages.all())

    @staticmethod
    def resolve_source_files(root: Lab, info) -> list[labs_loader.SourceFile]:
        return labs_loader.source_files(root)

    @staticmethod
    def resolve_instance(root: Lab, info) -> instance_service.InstanceView:
        c = ctx(info)
        return instance_service.view(c.instance_for(root), c.public_host)

    @staticmethod
    def resolve_solution_answers(root: Lab, info) -> list[SolutionAnswerView] | None:
        if not ctx(info).solution_visible(root):
            return None
        return [
            SolutionAnswerView(stage.title, task.prompt, str(task.accepted_answers[0]))
            for stage in root.stages.all()
            for task in stage.tasks.all()
            # A question checked by a pattern has no single answer to print.
            if task.kind == Task.Kind.QUESTION and task.accepted_answers and task.answer_type != "regex"
        ]

    @staticmethod
    def resolve_solution_fixes(root: Lab, info) -> list[SolutionFixView] | None:
        if not ctx(info).solution_visible(root):
            return None
        fixes = []
        for stage in root.stages.all():
            for task in stage.tasks.all():
                if task.kind != Task.Kind.FIX:
                    continue
                correct = next((option for option in task.options.all() if option.correct), None)
                if correct is not None:
                    fixes.append(SolutionFixView(stage.title, task.prompt, correct.diff, correct.why, task.explanation))
        return fixes

    @staticmethod
    def resolve_takeaway(root: Lab, info) -> str | None:
        if not ctx(info).solution_visible(root):
            return None
        return root.takeaway or None

    @staticmethod
    def resolve_solution(root: Lab, info) -> str | None:
        if not ctx(info).solution_visible(root):
            return None
        return root.solution or None

    @staticmethod
    def resolve_can_open_solution(root: Lab, info) -> bool:
        c = ctx(info)
        return c.team is not None and not c.solution_visible(root) and solutions.can_open(root, c.event)

    @staticmethod
    def resolve_solution_opened(root: Lab, info) -> bool:
        return root.id in ctx(info).opened_labs

    @staticmethod
    def resolve_team_points(root: Lab, info) -> int:
        return ctx(info).progress(root).points

    @staticmethod
    def resolve_total_points(root: Lab, info) -> int:
        return scoring.stage_total(root.difficulty) * len(root.stages.all())

    @staticmethod
    def resolve_solvers(root: Lab, info) -> list[scoring.Solver]:
        return scoring.lab_solvers([stage.pk for stage in root.stages.all()], ctx(info).solvers)

    @staticmethod
    def resolve_tasks_closed(root: Lab, info) -> int:
        return ctx(info).progress(root).tasks_closed

    @staticmethod
    def resolve_tasks_done(root: Lab, info) -> int:
        return ctx(info).progress(root).tasks_done

    @staticmethod
    def resolve_tasks_total(root: Lab, info) -> int:
        return ctx(info).progress(root).tasks_total


# ---- leaderboard ----


class LeaderboardStageType(graphene.ObjectType):
    """Value and solves of a stage."""

    class Meta:
        name = "LeaderboardStage"
        default_resolver = allow("key", "value", "solves")

    key = graphene.String(required=True)
    value = graphene.Int(required=True)
    solves = graphene.Int(required=True)


class LeaderboardLabType(graphene.ObjectType):
    """Per-lab values."""

    class Meta:
        name = "LeaderboardLab"
        default_resolver = allow("slug", "title", "stages")

    slug = graphene.String(required=True)
    title = graphene.String(required=True)
    stages = graphene.List(graphene.NonNull(LeaderboardStageType), required=True)


class LeaderboardRowType(graphene.ObjectType):
    """One team on the leaderboard (root: ``scoring.LeaderboardRow``)."""

    class Meta:
        name = "LeaderboardRow"
        default_resolver = allow("rank", "team_id", "team_name", "score", "flags", "fixes", "hints", "last_flag_at")

    rank = graphene.Int(required=True)
    team_id = graphene.Int(required=True)
    team_name = graphene.String(required=True)
    score = graphene.Int(required=True)
    flags = graphene.Int(required=True)
    fixes = graphene.Int(required=True)
    hints = graphene.Int(required=True)
    last_flag_at = graphene.DateTime()
    is_viewer = graphene.Boolean(required=True)

    @staticmethod
    def resolve_is_viewer(root: scoring.LeaderboardRow, info) -> bool:
        return root.team_id == ctx(info).team_id


class LeaderboardType(graphene.ObjectType):
    """The leaderboard (root: ``scoring.Leaderboard``); public, also for the projector."""

    class Meta:
        name = "Leaderboard"
        default_resolver = allow("frozen", "frozen_at", "rows")

    frozen = graphene.Boolean(required=True)
    frozen_at = graphene.DateTime(
        description="When it froze, while the session goes on; null when live and for the final results."
    )
    rows = graphene.List(graphene.NonNull(LeaderboardRowType), required=True)
    labs = graphene.List(graphene.NonNull(LeaderboardLabType), required=True)

    @staticmethod
    def resolve_labs(root: scoring.Leaderboard, info) -> list[scoring.LeaderboardLab]:
        c = ctx(info)
        # Before the start, lab names stay hidden from teams (as in Query.labs).
        if c.event.state == EventModel.State.PENDING and not c.is_staff:
            return []
        return root.labs


# ---- facilitator ----


class ControlLabType(graphene.ObjectType):
    """A lab with its switches (root: ``Lab`` model)."""

    class Meta:
        name = "ControlLab"
        default_resolver = allow("slug", "number", "title", "enabled", "solution_revealed")

    slug = graphene.String(required=True)
    number = graphene.Int(required=True)
    title = graphene.String(required=True)
    format = graphene.Field(LabFormat, required=True)
    enabled = graphene.Boolean(required=True)
    solution_revealed = graphene.Boolean(required=True)

    @staticmethod
    def resolve_format(root: Lab, info) -> str:
        return root.format.upper()


@dataclass(frozen=True)
class ControlTeamRow:
    """A team as the facilitator sees it."""

    id: int
    name: str
    join_code: str
    score: int
    flags: int
    created_at: datetime


class ControlTeamType(graphene.ObjectType):
    """A team with its join code (staff only)."""

    class Meta:
        name = "ControlTeam"
        default_resolver = allow("id", "name", "join_code", "score", "flags", "created_at")

    id = graphene.Int(required=True)
    name = graphene.String(required=True)
    join_code = graphene.String(required=True)
    score = graphene.Int(required=True)
    flags = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)


@dataclass(frozen=True)
class ControlInstanceRow:
    """A running instance of any team."""

    lab_slug: str
    team_id: int
    team_name: str
    port: int
    remaining_seconds: int


class ControlInstanceType(graphene.ObjectType):
    """A running instance (staff only)."""

    class Meta:
        name = "ControlInstance"
        default_resolver = allow("lab_slug", "team_id", "team_name", "port", "remaining_seconds")

    lab_slug = graphene.String(required=True)
    team_id = graphene.Int(required=True)
    team_name = graphene.String(required=True)
    port = graphene.Int(required=True)
    remaining_seconds = graphene.Int(required=True)


class WrongAnswerType(graphene.ObjectType):
    """A common wrong answer (root: ``wrong_answers.WrongAnswer``)."""

    class Meta:
        name = "WrongAnswer"
        default_resolver = allow("lab_slug", "prompt", "answer", "count")

    task_id = graphene.ID(required=True)
    lab_slug = graphene.String(required=True)
    prompt = graphene.String(required=True)
    answer = graphene.String(required=True)
    count = graphene.Int(required=True)

    @staticmethod
    def resolve_task_id(root, info) -> str:
        return str(root.task_id)


@dataclass(frozen=True)
class ForeignFlagRow:
    """A valid flag submitted by a team it does not belong to."""

    lab_slug: str
    stage_key: str
    submitted_by_team_id: int
    submitted_by_team_name: str
    owner_team_id: int
    owner_team_name: str
    created_at: datetime


class ForeignFlagType(graphene.ObjectType):
    """A foreign flag submission (staff only)."""

    class Meta:
        name = "ForeignFlag"
        default_resolver = allow(
            "lab_slug",
            "stage_key",
            "submitted_by_team_id",
            "submitted_by_team_name",
            "owner_team_id",
            "owner_team_name",
            "created_at",
        )

    lab_slug = graphene.String(required=True)
    stage_key = graphene.String(required=True)
    submitted_by_team_id = graphene.Int(required=True)
    submitted_by_team_name = graphene.String(required=True)
    owner_team_id = graphene.Int(required=True)
    owner_team_name = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)


MAX_LIST_LIMIT = 200


def _limit(value: int | None, default: int = 50) -> int:
    if value is None:
        return default
    return max(1, min(int(value), MAX_LIST_LIMIT))


class ControlType(graphene.ObjectType):
    """The facilitator's Control page. Every resolver is staff-only, also below ``Query.control``."""

    class Meta:
        name = "Control"
        default_resolver = allow()

    event = graphene.Field(EventType, required=True)
    default_lifetime_minutes = graphene.Int(required=True)
    max_instances = graphene.Int(required=True, description="Instances one team may run at once.")
    solutions_on_demand = graphene.Boolean(
        required=True, description="Teams may open a lab's solution themselves, and then earn no more points on it."
    )
    freeze_percent = graphene.Int(
        description="The leaderboard freezes once this share of the session time is used; null: never."
    )
    labs = graphene.List(graphene.NonNull(ControlLabType), required=True)
    teams = graphene.List(graphene.NonNull(ControlTeamType), required=True)
    instances = graphene.List(graphene.NonNull(ControlInstanceType), required=True)
    wrong_answers = graphene.List(
        graphene.NonNull(WrongAnswerType), required=True, limit=graphene.Int(default_value=50)
    )
    foreign_flags = graphene.List(
        graphene.NonNull(ForeignFlagType),
        required=True,
        limit=graphene.Int(default_value=50),
        description="Valid flags submitted by a team they do not belong to.",
    )

    @staticmethod
    @staff_only
    def resolve_event(root, info) -> EventModel:
        return ctx(info).event

    @staticmethod
    @staff_only
    def resolve_max_instances(root, info) -> int:
        return ctx(info).event.max_instances

    @staticmethod
    @staff_only
    def resolve_solutions_on_demand(root, info) -> bool:
        return ctx(info).event.solutions_on_demand

    @staticmethod
    @staff_only
    def resolve_freeze_percent(root, info) -> int | None:
        return ctx(info).event.freeze_percent

    @staticmethod
    @staff_only
    def resolve_default_lifetime_minutes(root, info) -> int:
        return ctx(info).event.default_lifetime_minutes

    @staticmethod
    @staff_only
    def resolve_labs(root, info) -> list[Lab]:
        return list(Lab.objects.filter(present=True).order_by("number"))

    @staticmethod
    @staff_only
    def resolve_teams(root, info) -> list[ControlTeamRow]:
        rows = ctx(info).live_rows
        result = []
        for team in Team.objects.order_by("created_at", "id"):
            row = rows.get(team.pk)
            result.append(
                ControlTeamRow(
                    id=team.pk,
                    name=team.name,
                    join_code=team.join_code,
                    score=row.score if row else 0,
                    flags=row.flags if row else 0,
                    created_at=team.created_at,
                )
            )
        return result

    @staticmethod
    @staff_only
    def resolve_instances(root, info) -> list[ControlInstanceRow]:
        try:
            running = spawner_client.get_client().list_instances()
        except spawner_client.SpawnerError:
            return []
        names = dict(Team.objects.filter(pk__in={i.team_id for i in running}).values_list("id", "name"))
        names[instance_service.FACILITATOR_ID] = instance_service.FACILITATOR_NAME
        return [
            ControlInstanceRow(
                lab_slug=i.lab,
                team_id=i.team_id,
                team_name=names.get(i.team_id, "(deleted team)"),
                port=i.port,
                remaining_seconds=i.remaining_seconds,
            )
            for i in sorted(running, key=lambda i: (i.team_id, i.lab))
        ]

    @staticmethod
    @staff_only
    def resolve_wrong_answers(root, info, limit: int | None = 50) -> list:
        return wrong_answers.common_wrong_answers(_limit(limit))

    @staticmethod
    @staff_only
    def resolve_foreign_flags(root, info, limit: int | None = 50) -> list[ForeignFlagRow]:
        return [
            ForeignFlagRow(
                lab_slug=item.lab_slug,
                stage_key=item.stage_key,
                submitted_by_team_id=item.team_id,
                submitted_by_team_name=item.team_name,
                owner_team_id=item.owner_team_id or 0,
                owner_team_name=item.owner_team_name or "(deleted team)",
                created_at=item.created_at,
            )
            for item in wrong_answers.foreign_flag_attempts(_limit(limit))
        ]
