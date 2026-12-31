"""Per-request context: who the viewer is, plus per-request caches that keep the lab list cheap.

One ``RequestContext`` is attached to each GraphQL request (``info.context.ctf``). It computes the
viewer's team, staff flag, event, stage values, task states, lab progress and the team's instances
once per request, in batches, instead of once per lab or task. Mutations call ``reset()`` so that
anything resolved after a mutation (its payload, or the next aliased mutation) sees fresh data.
"""

import logging
import secrets
from datetime import datetime
from functools import cached_property
from typing import Any

from django.conf import settings
from django.db.models import Prefetch
from django.http import HttpRequest
from django.http.request import split_domain_port

from ctf.models import Completion, Event, FixOption, HintTaken, Lab, Stage, Task, Team
from ctf.services import catalog, instances, scoring, solutions, spawner_client, submissions, teams
from ctf.services import event as event_service
from ctf.services.spawner_client import SpawnedInstance, SpawnerError

logger = logging.getLogger("ctf.graphql")

SESSION_TEAM_ID = "ctf_team_id"
SESSION_TEAM_CODE = "ctf_team_code"
SESSION_BROWSER_ID = "ctf_browser"

_CACHED = (
    "team",
    "event",
    "scores",
    "solvers",
    "leaderboard",
    "captured_stage_ids",
    "hint_stage_ids",
    "hint_task_ids",
    "opened_labs",
    "earned_task_ids",
    "team_instances",
    "leaderboard_rows",
    "live_rows",
)


def client_ip(request: HttpRequest) -> str:
    """The client address: REMOTE_ADDR, or the X-Forwarded-For entry added by the trusted proxies."""
    proxies = settings.CTF_PROXY_COUNT
    if proxies > 0:
        forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
        if len(forwarded) >= proxies:
            return forwarded[-proxies][:64]
    return request.META.get("REMOTE_ADDR", "")[:64]


def lab_queryset(labs) -> Any:
    """Prefetch stages, tasks and fix options in three queries, whatever the number of labs."""
    return labs.prefetch_related(
        Prefetch("stages", queryset=Stage.objects.order_by("order", "id")),
        Prefetch("stages__tasks", queryset=Task.objects.order_by("order", "id")),
        Prefetch("stages__tasks__options", queryset=FixOption.objects.order_by("order", "id")),
    )


class RequestContext:
    """Viewer identity and per-request caches."""

    def __init__(self, request: HttpRequest) -> None:
        self.request = request
        self.spawner_error: SpawnerError | None = None
        self.reset()

    def reset(self) -> None:
        """Forget cached data (called after every mutation)."""
        for name in _CACHED:
            self.__dict__.pop(name, None)
        self._labs: dict[int, Lab] = {}
        self._statuses: dict[int, submissions.TaskStatus] = {}
        self._progress: dict[int, scoring.LabProgress] = {}

    # ---- identity ----

    @property
    def is_staff(self) -> bool:
        """A logged-in, active Django staff user (the facilitator)."""
        user = getattr(self.request, "user", None)
        return bool(user is not None and user.is_authenticated and user.is_active and user.is_staff)

    @cached_property
    def team(self) -> Team | None:
        """The viewer's team from the session; None when the team was deleted or its code changed."""
        session = self.request.session
        team_id = session.get(SESSION_TEAM_ID)
        if not isinstance(team_id, int):
            return None
        team = teams.get_team(team_id)
        if team is None or team.join_code != session.get(SESSION_TEAM_CODE):
            return None
        return team

    @property
    def team_id(self) -> int | None:
        """The viewer's team id, or None."""
        return self.team.id if self.team else None

    @property
    def instance_owner(self) -> instances.Owner | None:
        """Whose instances the viewer controls: the team's, or test ones for a facilitator without a team."""
        if self.team is not None:
            return self.team
        return instances.Facilitator() if self.is_staff else None

    def login_team(self, team: Team) -> None:
        """Store the team in the session, under a new session key (no session fixation)."""
        self.request.session.cycle_key()
        self.request.session[SESSION_TEAM_ID] = team.id
        self.request.session[SESSION_TEAM_CODE] = team.join_code
        self.reset()

    def logout_team(self) -> None:
        """Remove the team from the session (a staff login in the same session is kept)."""
        self.request.session.pop(SESSION_TEAM_ID, None)
        self.request.session.pop(SESSION_TEAM_CODE, None)
        self.request.session.cycle_key()
        self.reset()

    @property
    def ip(self) -> str:
        """The client address used for rate limits."""
        return client_ip(self.request)

    def session_key(self) -> str:
        """A random id of this browser session for per-session rate limits.

        Stored inside the session, so it survives ``cycle_key()`` on login and leave (the session
        key itself changes then). Dropping the cookie gives a new id; the per-address limit covers that.
        """
        browser_id = self.request.session.get(SESSION_BROWSER_ID)
        if not isinstance(browser_id, str):
            browser_id = secrets.token_hex(16)
            self.request.session[SESSION_BROWSER_ID] = browser_id
        return browser_id

    @property
    def public_host(self) -> str:
        """Host for instance URLs: CTF_PUBLIC_HOST, else the request's host without its port."""
        if settings.CTF_PUBLIC_HOST:
            return settings.CTF_PUBLIC_HOST
        domain, _ = split_domain_port(self.request.get_host())
        return domain or "127.0.0.1"

    # ---- event and scores ----

    @cached_property
    def event(self) -> Event:
        """The event (read once per request)."""
        return event_service.get_event()

    @cached_property
    def scores(self) -> dict[int, scoring.StageScore]:
        """Stage values and solve counts."""
        return scoring.stage_scores(self.event)

    @cached_property
    def solvers(self) -> dict[int, list[scoring.Solver]]:
        """Teams that solved each stage, in order; other teams' solves stop at the freeze."""
        return scoring.stage_solvers(self.event, self.team_id)

    @cached_property
    def leaderboard(self) -> scoring.Leaderboard:
        """The public leaderboard (live or frozen), the same for everyone: it may be on a projector."""
        return scoring.leaderboard(self.event)

    @cached_property
    def leaderboard_rows(self) -> dict[int, scoring.LeaderboardRow]:
        """Rows of the public leaderboard by team id."""
        return {row.team_id: row for row in self.leaderboard.rows}

    @cached_property
    def live_rows(self) -> dict[int, scoring.LeaderboardRow]:
        """Rows without the freeze: for staff, and for the viewer's own score."""
        if self.event.leaderboard_frozen_at is None:
            return self.leaderboard_rows
        return {row.team_id: row for row in scoring.live_leaderboard(self.event).rows}

    # ---- labs ----

    def _remember(self, labs: list[Lab]) -> list[Lab]:
        for lab in labs:
            self._labs.setdefault(lab.id, lab)
        return labs

    def visible_labs(self) -> list[Lab]:
        """Labs the viewer may see, with stages, tasks and options prefetched."""
        return self._remember(list(lab_queryset(catalog.visible_labs(self.is_staff, self.event))))

    def visible_lab(self, slug: str) -> Lab | None:
        """One visible lab by slug, or None."""
        if not isinstance(slug, str) or len(slug) > 64:
            return None
        labs = list(lab_queryset(catalog.visible_labs(self.is_staff, self.event).filter(slug=slug)))
        return self._remember(labs)[0] if labs else None

    def visible_lab_by_id(self, lab_id: int) -> Lab | None:
        """One visible lab by id (fresh from the database), or None."""
        labs = list(lab_queryset(catalog.visible_labs(self.is_staff, self.event).filter(pk=lab_id)))
        return self._remember(labs)[0] if labs else None

    def _known_tasks(self) -> list[Task]:
        return [task for lab in self._labs.values() for stage in lab.stages.all() for task in stage.tasks.all()]

    def task_status(self, task: Task) -> submissions.TaskStatus:
        """The team's state on a task; computed for every task of the loaded labs at once."""
        if task.id not in self._statuses:
            tasks = [t for t in self._known_tasks() if t.id not in self._statuses]
            if task.id not in {t.id for t in tasks}:
                tasks.append(task)
            self._statuses.update(submissions.task_statuses(self.team, tasks))
        return self._statuses[task.id]

    def progress(self, lab: Lab) -> scoring.LabProgress:
        """The team's points and done tasks on a lab; computed for every loaded lab at once."""
        if lab.id not in self._progress:
            ids = {lab.id} | {i for i in self._labs if i not in self._progress}
            self._progress.update(
                scoring.labs_progress(self.team_id, sorted(ids), self.event, self.scores, self.opened_labs)
            )
        return self._progress[lab.id]

    @cached_property
    def captured_stage_ids(self) -> set[int]:
        """Stages whose flag the team captured."""
        if self.team is None:
            return set()
        return set(
            Completion.objects.filter(team=self.team, task__kind=Task.Kind.FLAG).values_list(
                "task__stage_id", flat=True
            )
        )

    @cached_property
    def hint_stage_ids(self) -> set[int]:
        """Stages whose own hint (the flag task's) the team took."""
        if self.team is None:
            return set()
        return set(
            HintTaken.objects.filter(team=self.team, task__kind=Task.Kind.FLAG).values_list("stage_id", flat=True)
        )

    @cached_property
    def hint_task_ids(self) -> set[int]:
        """Tasks whose hint the team took."""
        if self.team is None:
            return set()
        return set(HintTaken.objects.filter(team=self.team).values_list("task_id", flat=True))

    @cached_property
    def opened_labs(self) -> dict[int, datetime]:
        """Labs whose solution the team opened itself, and when."""
        return solutions.opened_labs(self.team_id)

    @cached_property
    def earned_task_ids(self) -> set[int]:
        """Tasks the team solved before it opened their lab's solution (only the labs it opened)."""
        rows = Completion.objects.filter(team=self.team, task__stage__lab_id__in=list(self.opened_labs))
        return {
            task_id
            for task_id, lab_id, at in rows.values_list("task_id", "task__stage__lab_id", "created_at")
            if at < self.opened_labs[lab_id]
        }

    def worthless(self, task: Task) -> bool:
        """True when the team opened the lab's solution before it solved this task."""
        return task.stage.lab_id in self.opened_labs and task.id not in self.earned_task_ids

    def solution_visible(self, lab: Lab) -> bool:
        """Staff, everyone once the facilitator revealed it, or a team that opened it."""
        return catalog.solution_visible(lab, self.is_staff) or lab.id in self.opened_labs

    def lifetime_minutes(self, lab: Lab) -> int:
        """Instance lifetime of a lab."""
        return event_service.lab_lifetime_minutes(lab, self.event)

    # ---- instances ----

    @cached_property
    def team_instances(self) -> dict[str, SpawnedInstance]:
        """The viewer's running instances by lab slug: one spawner call per request.

        If the spawner is down, every lab shows STOPPED; the error only surfaces on Start.
        """
        owner = self.instance_owner
        if owner is None:
            return {}
        try:
            return {i.lab: i for i in spawner_client.get_client().list_instances(owner.id)}
        except SpawnerError as exc:
            self.spawner_error = exc
            logger.warning("Instance list unavailable for team %s: %s", owner.id, exc.code)
            return {}

    def instance_for(self, lab: Lab) -> SpawnedInstance | None:
        """The team's instance of a lab, or None."""
        return self.team_instances.get(lab.slug)
