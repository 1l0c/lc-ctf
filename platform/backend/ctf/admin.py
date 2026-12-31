"""Django admin registrations for facilitators (read-mostly; the Control page is the main tool)."""

from django.contrib import admin

from ctf.models import Attempt, Completion, Event, FixOption, HintTaken, Lab, SolutionOpened, Stage, Task, Team


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    """Teams with their join codes."""

    list_display = ("id", "name", "join_code", "created_at")
    search_fields = ("name", "join_code")
    readonly_fields = ("created_at",)


class StageInline(admin.TabularInline):
    """Stages of a lab."""

    model = Stage
    extra = 0
    fields = ("key", "order", "title")
    readonly_fields = fields
    can_delete = False
    show_change_link = True


@admin.register(Lab)
class LabAdmin(admin.ModelAdmin):
    """Labs; content comes from lab.toml, only the switches are edited here."""

    list_display = ("number", "slug", "title", "format", "difficulty", "session1", "enabled", "solution_revealed")
    list_editable = ("enabled", "solution_revealed")
    list_filter = ("format", "enabled", "session1", "present")
    search_fields = ("slug", "title")
    inlines = [StageInline]
    readonly_fields = (
        "slug", "number", "title", "category", "tag", "difficulty", "format", "session1",
        "lifetime_minutes", "description", "solution", "source_files", "present", "updated_at",
    )  # fmt: skip


class TaskInline(admin.TabularInline):
    """Tasks of a stage."""

    model = Task
    extra = 0
    fields = ("key", "kind", "order", "prompt", "answer_type", "accepted_answers")
    show_change_link = True


@admin.register(Stage)
class StageAdmin(admin.ModelAdmin):
    """Stages with their tasks."""

    list_display = ("lab", "key", "title")
    list_filter = ("lab",)
    inlines = [TaskInline]


class FixOptionInline(admin.TabularInline):
    """Options of a fix question."""

    model = FixOption
    extra = 0


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    """Tasks; accepted answers can be edited (or use "accept and regrade" on the Control page)."""

    list_display = ("stage", "key", "kind", "answer_type")
    list_filter = ("kind", "stage__lab")
    inlines = [FixOptionInline]


@admin.register(Completion)
class CompletionAdmin(admin.ModelAdmin):
    """Solved tasks."""

    list_display = ("team", "task", "created_at")
    list_filter = ("task__kind", "task__stage__lab")


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    """Wrong answers, fix answers and foreign flag submissions."""

    list_display = ("team", "task", "answer", "correct", "flag_owner", "created_at")
    list_filter = ("correct", "task__kind", "task__stage__lab")
    search_fields = ("answer", "team__name")


@admin.register(HintTaken)
class HintTakenAdmin(admin.ModelAdmin):
    """Hints taken."""

    list_display = ("team", "stage", "created_at")


@admin.register(SolutionOpened)
class SolutionOpenedAdmin(admin.ModelAdmin):
    """Solutions that teams opened themselves; deleting a row gives the team its points back."""

    list_display = ("team", "lab", "created_at")
    list_filter = ("lab",)


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """The session singleton."""

    list_display = ("state", "started_at", "ends_at", "ended_at", "default_lifetime_minutes", "max_instances")
    readonly_fields = ("frozen_scoreboard",)
