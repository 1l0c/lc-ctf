"""Scoring: fixed task points, team scores and the leaderboard (labs.md, "Rules").

- A stage's total depends on its lab's difficulty: easy 100, medium 300, hard 500,
  insane 700.
- Guiding questions are a flat 10. A correct fix is worth a fifth of the stage's total
  (20, 60, 100 or 140). The flag is worth what is left, so it is the largest part. Values are fixed:
  they do not change as more teams solve a stage.
- A hint costs 5 on a question (half its value) and 10 on a flag.
- A team that opens a lab's solution itself gets 0 points for that lab: its answers, solves and
  hints there no longer count, before or after.
- Ties: earliest last flag capture, then fewer hints.
- Near the end of a timed session the public leaderboard freezes: it, and the lists of teams that
  solved a lab, show nothing recorded after that moment. Teams still see their own points.
- When the session ends, a snapshot is stored on the event and served from then on; live
  calculations also ignore anything recorded after the end.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

from django.db.models import Count, Exists, OuterRef, Q, QuerySet

from ctf.models import Attempt, Completion, Event, HintTaken, Lab, SolutionOpened, Stage, Task, Team
from ctf.services import event as event_service

MAX_VALUE = 500
MIN_VALUE = 10
QUESTION_POINTS = 10
# A correct fix is worth this share of its stage's total.
FIX_DIVISOR = 5
# Total points of a stage (questions + flag + fixes) by the lab's difficulty.
STAGE_TOTALS = {"easy": 100, "medium": 300, "hard": 500, "insane": 700}
# A hint costs half of what the task is worth at most: a question's hint 5, a flag's hint 10.
HINT_COST = 10
QUESTION_HINT_COST = 5
# A question closes for a team after this many wrong answers (enforced in submissions).
MAX_QUESTION_ATTEMPTS = 3


@dataclass(frozen=True)
class Solver:
    """A team that captured a stage's flag, and when."""

    team_id: int
    team_name: str
    solved_at: datetime


@dataclass(frozen=True)
class StageScore:
    """Current value and solve count of a stage."""

    stage_id: int
    value: int
    solves: int
    # Points of a correct fix in this stage.
    fix: int = 0


@dataclass(frozen=True)
class LeaderboardRow:
    """One team on the leaderboard (maps to ``LeaderboardRow``)."""

    rank: int
    team_id: int
    team_name: str
    score: int
    flags: int
    fixes: int
    hints: int
    last_flag_at: datetime | None


@dataclass(frozen=True)
class LeaderboardStage:
    """Value and solves of one stage on the leaderboard."""

    key: str
    value: int
    solves: int


@dataclass(frozen=True)
class LeaderboardLab:
    """Per-lab values on the leaderboard."""

    slug: str
    title: str
    stages: list[LeaderboardStage] = field(default_factory=list)


@dataclass(frozen=True)
class Leaderboard:
    """The leaderboard (maps to ``Leaderboard``)."""

    frozen: bool
    rows: list[LeaderboardRow]
    labs: list[LeaderboardLab]
    # When it froze, while the session still goes on; None for a live or a final leaderboard.
    frozen_at: datetime | None = None


@dataclass(frozen=True)
class LabProgress:
    """A team's progress on one lab."""

    points: int
    tasks_done: int
    tasks_total: int
    # Tasks the team can no longer answer and did not get right: a question after three wrong
    # answers, a fix question answered wrongly.
    tasks_closed: int = 0


def stage_total(difficulty: str) -> int:
    """Total points of a stage of a lab with this difficulty."""
    return STAGE_TOTALS.get(difficulty, MAX_VALUE)


def fix_points(total: int) -> int:
    """Points of a correct fix in a stage worth ``total``."""
    return total // FIX_DIVISOR


def flag_top(questions: int, fixes: int, total: int = MAX_VALUE) -> int:
    """Value of a stage's flag: the stage's total minus its questions and fixes."""
    return max(MIN_VALUE, total - QUESTION_POINTS * questions - fix_points(total) * fixes)


def stage_fix_points() -> dict[int, int]:
    """Return ``{stage_id: points of a correct fix}`` for every stage."""
    return {
        stage_id: fix_points(stage_total(difficulty))
        for stage_id, difficulty in Stage.objects.values_list("id", "lab__difficulty")
    }


def flag_tops() -> dict[int, int]:
    """Return ``{stage_id: value of its flag}`` for every stage."""
    counts: dict[int, dict[str, int]] = defaultdict(lambda: {Task.Kind.QUESTION: 0, Task.Kind.FIX: 0})
    rows = Task.objects.exclude(kind=Task.Kind.FLAG).values_list("stage_id", "kind").annotate(n=Count("id"))
    for stage_id, kind, n in rows:
        counts[stage_id][kind] = n
    return {
        stage_id: flag_top(
            counts[stage_id][Task.Kind.QUESTION], counts[stage_id][Task.Kind.FIX], stage_total(difficulty)
        )
        for stage_id, difficulty in Stage.objects.values_list("id", "lab__difficulty")
    }


def lab_total_points(lab: Lab) -> int:
    """Total points a team can earn on a lab: every stage's total (hints not counted)."""
    return stage_total(lab.difficulty) * lab.stages.count()


def hint_cost(kind: str) -> int:
    """Points a hint costs on a task of this kind."""
    return QUESTION_HINT_COST if kind == Task.Kind.QUESTION else HINT_COST


def awarded_points(team_id: int, task: Task) -> int:
    """Points the team gets for solving this task now: none once it has opened the lab's solution."""
    if SolutionOpened.objects.filter(team_id=team_id, lab_id=task.stage.lab_id).exists():
        return 0
    return task_points(task.kind, stage_scores().get(task.stage_id))


def task_points(kind: str, score: StageScore | None = None) -> int:
    """Points of a task: flat for QUESTION, the stage's fix and flag values otherwise."""
    if kind == Task.Kind.QUESTION:
        return QUESTION_POINTS
    if score is None:
        return 0
    return score.fix if kind == Task.Kind.FIX else score.value


def _cutoff(event: Event) -> datetime | None:
    return event.ended_at if event.state == Event.State.ENDED else None


def _without_opened(rows: QuerySet, lab_field: str, opened: QuerySet) -> QuerySet:
    """Drop what teams did on labs whose solution they opened; ``lab_field`` leads from a row to its lab."""
    return rows.filter(~Exists(opened.filter(team_id=OuterRef("team_id"), lab_id=OuterRef(lab_field))))


def _opened(cutoff: datetime | None) -> QuerySet:
    opened = SolutionOpened.objects.all()
    return opened if cutoff is None else opened.filter(created_at__lte=cutoff)


def _live_stage_scores(event: Event, cutoff: datetime | None) -> dict[int, StageScore]:
    completions = Completion.objects.filter(task__kind=Task.Kind.FLAG)
    if cutoff is not None:
        completions = completions.filter(created_at__lte=cutoff)
    completions = _without_opened(completions, "task__stage__lab_id", _opened(cutoff))
    solves = dict(completions.values_list("task__stage_id").annotate(n=Count("id")).values_list("task__stage_id", "n"))
    fixes = stage_fix_points()
    return {
        stage_id: StageScore(stage_id, top, solves.get(stage_id, 0), fixes.get(stage_id, 0))
        for stage_id, top in flag_tops().items()
    }


def stage_solvers(event: Event | None = None, viewer_team_id: int | None = None) -> dict[int, list[Solver]]:
    """Return ``{stage_id: [Solver, ...]}``: the teams that solved each stage, first one first.

    - Guided lab: a team counts once it has finished every task (questions, flag and fix);
      the flag alone is not enough. Ordered by when it finished its last task.
    - Chained lab: a team counts for a stage once it has captured that stage's flag.
      Ordered by when it captured it.

    Nothing after the end of the session is counted. While the leaderboard is frozen, nothing
    after the freeze is either, except what the viewer's own team (``viewer_team_id``) did.
    A team that opened the lab's solution is not a solver.
    """
    event = event or event_service.get_event()
    task_counts = dict(Task.objects.values_list("stage_id").annotate(n=Count("id")).values_list("stage_id", "n"))
    chained = set(Stage.objects.filter(lab__format=Lab.Format.CHAINED).values_list("id", flat=True))
    completions = Completion.objects.all()
    cutoff = _cutoff(event)
    opened = _opened(cutoff)
    if cutoff is not None:
        completions = completions.filter(created_at__lte=cutoff)
    elif event.leaderboard_frozen_at is not None:
        seen = Q(created_at__lte=event.leaderboard_frozen_at) | Q(team_id=viewer_team_id)
        completions, opened = completions.filter(seen), opened.filter(seen)
    completions = _without_opened(completions, "task__stage__lab_id", opened)
    # (stage, team) -> [tasks done, time of the last one, team name]
    progress: dict[tuple[int, int], list] = {}
    solvers: dict[int, list[Solver]] = defaultdict(list)
    rows = completions.order_by("created_at", "id").values_list(
        "task__stage_id", "team_id", "team__name", "created_at", "task__kind"
    )
    for stage_id, team_id, team_name, created_at, kind in rows:
        if stage_id in chained:
            if kind == Task.Kind.FLAG:
                solvers[stage_id].append(Solver(team_id, team_name, created_at))
            continue
        item = progress.setdefault((stage_id, team_id), [0, created_at, team_name])
        item[0] += 1
        item[1] = created_at
    for (stage_id, team_id), (done, finished_at, team_name) in progress.items():
        if done >= task_counts.get(stage_id, 0) > 0:
            solvers[stage_id].append(Solver(team_id, team_name, finished_at))
    for entries in solvers.values():
        entries.sort(key=lambda solver: (solver.solved_at, solver.team_id))
    return dict(solvers)


def lab_solvers(stage_ids: list[int], by_stage: dict[int, list[Solver]]) -> list[Solver]:
    """Teams that solved a whole lab, given its stages in order and ``stage_solvers()``.

    A team counts once it is a solver of every stage, at the time it completed the last of
    them. For a guided lab that is its single stage's list; for a chain, the teams that
    captured every flag. First team first.
    """
    if not stage_ids:
        return []
    finished: dict[int, Solver] | None = None
    for stage_id in stage_ids:
        here = {solver.team_id: solver for solver in by_stage.get(stage_id, [])}
        if finished is None:
            finished = here
            continue
        finished = {
            team_id: (solver if solver.solved_at >= here[team_id].solved_at else here[team_id])
            for team_id, solver in finished.items()
            if team_id in here
        }
    return sorted((finished or {}).values(), key=lambda solver: (solver.solved_at, solver.team_id))


def stage_scores(event: Event | None = None) -> dict[int, StageScore]:
    """Return ``{stage_id: StageScore}`` for every stage (frozen solve counts once the event ended)."""
    event = event or event_service.get_event()
    live = _live_stage_scores(event, _cutoff(event))
    frozen = (event.frozen_scoreboard or {}).get("stages") if event.state == Event.State.ENDED else None
    if frozen:
        for key, item in frozen.items():
            stage_id = int(key)
            if stage_id in live:
                # Task values always follow the current rule, so a question, a flag and a fix
                # of one lab add up to its total; only the solve count is frozen.
                current = live[stage_id]
                live[stage_id] = StageScore(stage_id, current.value, item["solves"], current.fix)
    return live


def _team_rows(event: Event, cutoff: datetime | None, scores: dict[int, StageScore]) -> list[LeaderboardRow]:
    completions = Completion.objects.select_related("task")
    hints = HintTaken.objects.all()
    if cutoff is not None:
        completions = completions.filter(created_at__lte=cutoff)
        hints = hints.filter(created_at__lte=cutoff)
    completions = _without_opened(completions, "task__stage__lab_id", _opened(cutoff))
    hints = _without_opened(hints, "stage__lab_id", _opened(cutoff))
    stats: dict[int, dict] = defaultdict(lambda: {"score": 0, "flags": 0, "fixes": 0, "hints": 0, "last": None})
    for completion in completions:
        item = stats[completion.team_id]
        kind = completion.task.kind
        if kind == Task.Kind.FLAG:
            score = scores.get(completion.task.stage_id)
            item["score"] += score.value if score else 0
            item["flags"] += 1
            if item["last"] is None or completion.created_at > item["last"]:
                item["last"] = completion.created_at
        else:
            item["score"] += task_points(kind, scores.get(completion.task.stage_id))
            item["fixes"] += 1 if kind == Task.Kind.FIX else 0
    for team_id, kind, n in hints.values_list("team_id", "task__kind").annotate(n=Count("id")):
        stats[team_id]["hints"] += n
        stats[team_id]["score"] -= hint_cost(kind) * n

    teams = list(Team.objects.order_by("created_at", "id").values_list("id", "name"))
    order = {team_id: index for index, (team_id, _) in enumerate(teams)}

    def sort_key(team: tuple[int, str]) -> tuple:
        item = stats[team[0]]
        last = item["last"]
        return (-item["score"], last is None, last or datetime.min, item["hints"], order[team[0]])

    rows: list[LeaderboardRow] = []
    previous: tuple | None = None
    for position, (team_id, name) in enumerate(sorted(teams, key=sort_key), start=1):
        item = stats[team_id]
        tie_key = (item["score"], item["last"], item["hints"])
        rank = rows[-1].rank if previous == tie_key and rows else position
        previous = tie_key
        rows.append(
            LeaderboardRow(
                rank=rank,
                team_id=team_id,
                team_name=name,
                score=item["score"],
                flags=item["flags"],
                fixes=item["fixes"],
                hints=item["hints"],
                last_flag_at=item["last"],
            )
        )
    return rows


def _lab_rows(scores: dict[int, StageScore]) -> list[LeaderboardLab]:
    labs = Lab.objects.filter(enabled=True, present=True).prefetch_related("stages").order_by("number")
    return [
        LeaderboardLab(
            slug=lab.slug,
            title=lab.title,
            stages=[
                LeaderboardStage(stage.key, scores[stage.id].value, scores[stage.id].solves)
                for stage in lab.stages.all()
                if stage.id in scores
            ],
        )
        for lab in labs
    ]


def _live_leaderboard(event: Event, cutoff: datetime | None) -> Leaderboard:
    scores = _live_stage_scores(event, cutoff)
    return Leaderboard(frozen=cutoff is not None, rows=_team_rows(event, cutoff, scores), labs=_lab_rows(scores))


def snapshot(cutoff: datetime) -> dict:
    """Return the JSON snapshot of the scoreboard at ``cutoff`` (stored when the event ends)."""
    probe = Event(state=Event.State.PENDING)
    scores = _live_stage_scores(probe, cutoff)
    board = Leaderboard(frozen=True, rows=_team_rows(probe, cutoff, scores), labs=_lab_rows(scores))
    rows = [
        {**asdict(row), "last_flag_at": row.last_flag_at.isoformat() if row.last_flag_at else None}
        for row in board.rows
    ]
    return {
        "teams": Team.objects.count(),
        "stages": {str(s.stage_id): {"value": s.value, "solves": s.solves, "fix": s.fix} for s in scores.values()},
        "rows": rows,
        "labs": [asdict(lab) for lab in board.labs],
    }


def _from_snapshot(data: dict) -> Leaderboard:
    rows = [
        LeaderboardRow(
            **{**row, "last_flag_at": datetime.fromisoformat(row["last_flag_at"]) if row["last_flag_at"] else None}
        )
        for row in data.get("rows", [])
    ]
    labs = [
        LeaderboardLab(lab["slug"], lab["title"], [LeaderboardStage(**stage) for stage in lab["stages"]])
        for lab in data.get("labs", [])
    ]
    return Leaderboard(frozen=True, rows=rows, labs=labs)


def refresh_snapshot() -> bool:
    """Recalculate the stored result of an ended session under the current scoring rule.

    Used after the point values change. Returns False when no session has ended.
    """
    event = Event.load()
    if event.state != Event.State.ENDED or event.ended_at is None:
        return False
    event.frozen_scoreboard = snapshot(cutoff=event.ended_at)
    event.save(update_fields=["frozen_scoreboard"])
    return True


def leaderboard(event: Event | None = None) -> Leaderboard:
    """Return the public leaderboard: live, then frozen near the end, then the final snapshot."""
    event = event or event_service.get_event()
    if event.state != Event.State.ENDED and event.leaderboard_frozen_at is not None:
        board = _live_leaderboard(event, event.leaderboard_frozen_at)
        return replace(board, frozen_at=event.leaderboard_frozen_at)
    return live_leaderboard(event)


def live_leaderboard(event: Event | None = None) -> Leaderboard:
    """Return the leaderboard without the freeze: for the facilitator and a team's own score only."""
    event = event or event_service.get_event()
    if event.state == Event.State.ENDED:
        if event.frozen_scoreboard:
            return _from_snapshot(event.frozen_scoreboard)
        return _live_leaderboard(event, _cutoff(event))
    return _live_leaderboard(event, None)


def team_row(team_id: int, event: Event | None = None) -> LeaderboardRow | None:
    """Return a team's row on the public leaderboard, or None if it is not on it."""
    return next((row for row in leaderboard(event).rows if row.team_id == team_id), None)


def team_score(team_id: int, event: Event | None = None) -> int:
    """Return a team's own total score: not affected by the freeze, final once the session has ended."""
    row = next((row for row in live_leaderboard(event).rows if row.team_id == team_id), None)
    return row.score if row else 0


def team_rank(team_id: int, event: Event | None = None) -> int | None:
    """Return a team's rank on the public leaderboard (1 is first), or None if it is not on it."""
    row = team_row(team_id, event)
    return row.rank if row else None


def lab_progress(team_id: int | None, lab: Lab, event: Event | None = None) -> LabProgress:
    """Return the points a team holds on a lab and how many of its tasks it has done.

    Points include flag values, question and fix points, minus hints taken on the lab; 0 once the
    team has opened the lab's solution.
    """
    return labs_progress(team_id, [lab.id], event)[lab.id]


def labs_progress(
    team_id: int | None,
    lab_ids: list[int],
    event: Event | None = None,
    scores: dict[int, StageScore] | None = None,
    opened: set[int] | None = None,
) -> dict[int, LabProgress]:
    """``lab_progress`` for many labs with a fixed number of queries: ``{lab_id: LabProgress}``.

    ``scores`` and ``opened`` (labs whose solution the team opened) are read here when not given.
    """
    lab_ids = list(lab_ids)
    tasks = list(Task.objects.filter(stage__lab_id__in=lab_ids).values_list("id", "kind", "stage_id", "stage__lab_id"))
    totals: dict[int, int] = dict.fromkeys(lab_ids, 0)
    for _, _, _, lab_id in tasks:
        totals[lab_id] += 1
    if team_id is None:
        return {lab_id: LabProgress(points=0, tasks_done=0, tasks_total=totals[lab_id]) for lab_id in lab_ids}
    event = event or event_service.get_event()
    cutoff = _cutoff(event)
    rows = list(
        Completion.objects.filter(team_id=team_id, task__stage__lab_id__in=lab_ids).values_list("task_id", "created_at")
    )
    done = {task_id for task_id, _ in rows}
    counted = {task_id for task_id, created_at in rows if cutoff is None or created_at <= cutoff}
    hints = HintTaken.objects.filter(team_id=team_id, stage__lab_id__in=lab_ids)
    if cutoff is not None:
        hints = hints.filter(created_at__lte=cutoff)
    hint_costs: dict[int, int] = defaultdict(int)
    for lab_id, kind, n in hints.values_list("stage__lab_id", "task__kind").annotate(n=Count("id")):
        hint_costs[lab_id] += hint_cost(kind) * n
    if opened is None:
        opened = set(SolutionOpened.objects.filter(team_id=team_id).values_list("lab_id", flat=True))
    scores = scores if scores is not None else stage_scores(event)
    wrong_counts: dict[int, int] = defaultdict(int)
    fix_answered: set[int] = set()
    attempts = Attempt.objects.filter(team_id=team_id, task__stage__lab_id__in=lab_ids, correct=False)
    for task_id, option_id in attempts.values_list("task_id", "option_id"):
        if option_id is None:
            wrong_counts[task_id] += 1
        else:
            fix_answered.add(task_id)
    points: dict[int, int] = dict.fromkeys(lab_ids, 0)
    done_count: dict[int, int] = dict.fromkeys(lab_ids, 0)
    closed_count: dict[int, int] = dict.fromkeys(lab_ids, 0)
    for task_id, kind, stage_id, lab_id in tasks:
        if task_id in done:
            done_count[lab_id] += 1
        elif (kind == Task.Kind.QUESTION and wrong_counts[task_id] >= MAX_QUESTION_ATTEMPTS) or (
            kind == Task.Kind.FIX and task_id in fix_answered
        ):
            closed_count[lab_id] += 1
        if task_id in counted:
            points[lab_id] += task_points(kind, scores.get(stage_id))
    return {
        lab_id: LabProgress(
            points=0 if lab_id in opened else points[lab_id] - hint_costs.get(lab_id, 0),
            tasks_done=done_count[lab_id],
            tasks_total=totals[lab_id],
            tasks_closed=closed_count[lab_id],
        )
        for lab_id in lab_ids
    }
