"""Which labs a viewer may see, and the facilitator's lab switches (docs/contracts.md, "Visibility")."""

from django.db.models import Case, IntegerField, QuerySet, Value, When

from ctf.models import Event, Lab
from ctf.services import event as event_service
from ctf.services.results import Result

PRESETS = ("all", "none")
DIFFICULTY_ORDER = ("easy", "medium", "hard", "insane")


def visible_labs(is_staff: bool, event: Event | None = None) -> QuerySet[Lab]:
    """Labs, easiest first (easy, medium, hard, insane), then by number.

    Staff see every lab on disk; teams see enabled labs once the event started.
    """
    rank = Case(
        *(When(difficulty=name, then=Value(index)) for index, name in enumerate(DIFFICULTY_ORDER)),
        default=Value(len(DIFFICULTY_ORDER)),
        output_field=IntegerField(),
    )
    labs = Lab.objects.filter(present=True).order_by(rank, "number")
    if is_staff:
        return labs
    event = event or event_service.get_event()
    if event.state == Event.State.PENDING:
        return labs.none()
    return labs.filter(enabled=True)


def get_visible_lab(slug: str, is_staff: bool, event: Event | None = None) -> Lab | None:
    """Return a lab by slug if the viewer may see it, else None."""
    return visible_labs(is_staff, event).filter(slug=slug).first()


def solution_visible(lab: Lab, is_staff: bool) -> bool:
    """True when the solution walkthrough may be shown (staff, or revealed by the facilitator)."""
    return is_staff or lab.solution_revealed


def set_lab_enabled(slug: str, enabled: bool) -> Result:
    """Switch a lab on or off. Errors: unknown_lab."""
    if not Lab.objects.filter(slug=slug).update(enabled=enabled):
        return Result.failure("unknown_lab", "No such lab.")
    return Result.success("Lab enabled." if enabled else "Lab disabled.")


def apply_lab_preset(preset: str) -> Result:
    """Switch every lab on (``all``) or off (``none``). Errors: bad_request."""
    if preset not in PRESETS:
        return Result.failure("bad_request", f"Preset must be one of {', '.join(PRESETS)}.")
    Lab.objects.update(enabled=preset == "all")
    return Result.success(f"Preset {preset} applied.")


def set_solution_revealed(slug: str, revealed: bool) -> Result:
    """Reveal or hide a lab's solution. Errors: unknown_lab."""
    if not Lab.objects.filter(slug=slug).update(solution_revealed=revealed):
        return Result.failure("unknown_lab", "No such lab.")
    return Result.success("Solution revealed." if revealed else "Solution hidden.")
