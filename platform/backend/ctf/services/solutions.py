"""Solutions on demand: a team opens a lab's solution itself and can earn no more points on the lab.

Off by default; the facilitator switches it on for the session. Opening is final. The
team keeps the points it has on the lab; what it answers later is worth 0 points (see ``scoring``).
"""

from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from ctf.models import Event, Lab, SolutionOpened, Team
from ctf.services import event as event_service
from ctf.services.results import Result

OPENED = "Solution opened: your team can earn no more points on this lab."


def can_open(lab: Lab, event: Event) -> bool:
    """True when a team that does not see the solution yet may open it now."""
    return bool(
        event.solutions_on_demand
        and lab.enabled
        and lab.solution
        and not lab.solution_revealed
        and event_service.is_running(event)
    )


def opened_labs(team_id: int | None) -> dict[int, datetime]:
    """Labs whose solution the team opened, and when: ``{lab_id: opened at}``."""
    if team_id is None:
        return {}
    return dict(SolutionOpened.objects.filter(team_id=team_id).values_list("lab_id", "created_at"))


def open_solution(team: Team | None, lab: Lab | None) -> Result:
    """Show a lab's solution to a team, which then earns no more points on the lab. Idempotent.

    Free, and not recorded, when the facilitator has revealed the solution to everyone.
    Errors: no_team, unknown_lab, no_solution, event_not_running, solutions_off.
    """
    if team is None:
        return Result.failure("no_team", "Join a team first.")
    if lab is None or not lab.enabled:
        return Result.failure("unknown_lab", "No such lab.")
    if lab.solution_revealed:
        return Result.success("The solution is already shown to everyone.")
    if lab.id in opened_labs(team.id):
        return Result.success("Solution already opened.")
    if not lab.solution:
        return Result.failure("no_solution", "This lab has no solution to show.")
    event = event_service.get_event()
    if not event_service.is_running(event):
        return Result.failure("event_not_running", "The session is not running.")
    if not can_open(lab, event):
        return Result.failure("solutions_off", "The facilitator has not allowed teams to open solutions.")
    try:
        with transaction.atomic():
            SolutionOpened.objects.create(team=team, lab=lab, created_at=timezone.now())
    except IntegrityError:
        return Result.success("Solution already opened.")
    return Result.success(OPENED)
