"""Data model of the CTF platform (plan.md, "Data model").

Instances are not stored here: the spawner is the source of truth for running instances.
"""

from django.db import models
from django.db.models import Q


class Team(models.Model):
    """A team of participants, joined with a code."""

    name = models.CharField(max_length=40, unique=True)
    join_code = models.CharField(max_length=16, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return self.name


class Lab(models.Model):
    """A lab loaded from labs/<slug>/lab.toml."""

    class Format(models.TextChoices):
        GUIDED = "guided", "Guided"
        CHAINED = "chained", "Chained"

    slug = models.SlugField(max_length=64, unique=True)
    number = models.PositiveIntegerField(unique=True)
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=200)
    tag = models.CharField(max_length=200)
    difficulty = models.CharField(max_length=20)
    format = models.CharField(max_length=10, choices=Format.choices)
    session1 = models.BooleanField(default=False)
    # Facilitator switches. `enabled` is set from `session1` on first load only.
    enabled = models.BooleanField(default=False)
    solution_revealed = models.BooleanField(default=False)
    # Null means "use the event's default lifetime".
    lifetime_minutes = models.PositiveIntegerField(null=True, blank=True)
    description = models.TextField()
    solution = models.TextField(blank=True)
    # Markdown: what to take away from the lab; shown with the solution.
    takeaway = models.TextField(blank=True)
    # Relative paths inside the lab folder shown in the source browser, in order.
    source_files = models.JSONField(default=list)
    # Optional lab.toml sections, stored as validated dicts in file order (labs_loader.CommitSpec
    # and AdvisorySpec): a repository history for the commit viewer, advisories for the advisory viewer.
    commits = models.JSONField(default=list, blank=True)
    advisories = models.JSONField(default=list, blank=True)
    # False when the lab folder or its lab.toml disappeared at the last sync.
    present = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["number"]

    def __str__(self) -> str:
        return f"{self.number}. {self.title}"


class Stage(models.Model):
    """One flag of a lab: one per guided lab, several per chain. Has a dynamic value."""

    lab = models.ForeignKey(Lab, on_delete=models.CASCADE, related_name="stages")
    key = models.CharField(max_length=64)
    order = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=200)
    hint = models.TextField(blank=True)

    class Meta:
        ordering = ["lab__number", "order"]
        constraints = [models.UniqueConstraint(fields=["lab", "key"], name="stage_unique_key")]

    def __str__(self) -> str:
        return f"{self.lab.slug}/{self.key}"


class Task(models.Model):
    """Something a team submits: a guiding question, the stage's flag, or a fix question."""

    class Kind(models.TextChoices):
        QUESTION = "question", "Question"
        FLAG = "flag", "Flag"
        FIX = "fix", "Fix"

    class AnswerType(models.TextChoices):
        IDENTIFIER = "identifier", "Identifier"
        NUMBER = "number", "Number"
        PATH = "path", "Path"
        REGEX = "regex", "Regex"
        TEXT = "text", "Text"

    stage = models.ForeignKey(Stage, on_delete=models.CASCADE, related_name="tasks")
    # Stable key within the stage: "q1".."q4", "flag", "fix1"...; used by the loader to upsert.
    key = models.CharField(max_length=16)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    order = models.PositiveIntegerField(default=0)
    prompt = models.TextField(blank=True)
    answer_type = models.CharField(max_length=12, choices=AnswerType.choices, blank=True)
    # QUESTION only. Never exposed to teams.
    accepted_answers = models.JSONField(default=list, blank=True)
    format_hint = models.CharField(max_length=200, blank=True)
    # Optional hint the team can take for points. A question's own hint from lab.toml; the
    # flag task carries its stage's hint. Never exposed until taken.
    hint = models.TextField(blank=True)
    # FIX only: shown after the team has answered.
    explanation = models.TextField(blank=True)

    class Meta:
        ordering = ["stage__lab__number", "stage__order", "order"]
        constraints = [models.UniqueConstraint(fields=["stage", "key"], name="task_unique_key")]

    def __str__(self) -> str:
        return f"{self.stage}/{self.key}"


class FixOption(models.Model):
    """One of the four diffs of a fix question; exactly one is correct."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="options")
    order = models.PositiveIntegerField()
    diff = models.TextField()
    correct = models.BooleanField(default=False)
    why = models.TextField(blank=True)

    class Meta:
        ordering = ["task", "order"]
        constraints = [models.UniqueConstraint(fields=["task", "order"], name="fixoption_unique_order")]

    def __str__(self) -> str:
        return f"{self.task} option {self.order}"


class Completion(models.Model):
    """A task a team has solved."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="completions")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="completions")
    # The answer the team gave, as typed (questions and flags), shown back to that team.
    answer = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["team", "task"], name="completion_unique")]

    def __str__(self) -> str:
        return f"{self.team} solved {self.task}"


class Attempt(models.Model):
    """A submitted answer that was not accepted, or any answer to a fix question.

    Used for rate limiting, the one-attempt rule on fix questions and the facilitator's
    wrong-answer view.
    """

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="attempts")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attempts")
    answer = models.CharField(max_length=200, blank=True)
    normalized = models.CharField(max_length=200, blank=True)
    correct = models.BooleanField(default=False)
    # FIX only: the chosen option.
    option = models.ForeignKey(FixOption, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    # FLAG only: set when the submitted flag is valid for another team.
    flag_owner = models.ForeignKey(Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["team", "task", "created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["team", "task"], condition=Q(option__isnull=False), name="attempt_one_fix_answer"
            )
        ]

    def __str__(self) -> str:
        return f"{self.team} -> {self.task}: {self.answer!r}"


class HintTaken(models.Model):
    """A team took the hint of a task (costs points once). ``stage`` is the task's stage."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="hints")
    stage = models.ForeignKey(Stage, on_delete=models.CASCADE, related_name="hints_taken")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="hints_taken")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["team", "task"], name="hint_unique_task")]

    def __str__(self) -> str:
        return f"{self.team} hint {self.task}"


class SolutionOpened(models.Model):
    """A team opened a lab's solution itself and earns no more points on it (``scoring``)."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="solutions_opened")
    lab = models.ForeignKey(Lab, on_delete=models.CASCADE, related_name="solutions_opened")
    created_at = models.DateTimeField()

    class Meta:
        verbose_name_plural = "solutions opened"
        constraints = [models.UniqueConstraint(fields=["team", "lab"], name="solution_opened_unique")]

    def __str__(self) -> str:
        return f"{self.team} opened the solution of {self.lab}"


class Event(models.Model):
    """The session: state, timer, defaults and the frozen scoreboard. A singleton (pk=1)."""

    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        PAUSED = "paused", "Paused"
        ENDED = "ended", "Ended"

    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    # Planned start while PENDING: the session starts by itself at this time (null: manual start).
    scheduled_start_at = models.DateTimeField(null=True, blank=True)
    # Timer the scheduled start uses (null: no timer).
    scheduled_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    # Null while running means the event has no timer.
    ends_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    # Remaining seconds saved when paused (null when the event has no timer).
    paused_remaining_seconds = models.PositiveIntegerField(null=True, blank=True)
    # Length of the timer without pauses, extensions included (null: no timer).
    timer_seconds = models.PositiveIntegerField(null=True, blank=True)
    default_lifetime_minutes = models.PositiveIntegerField(default=15)
    # How many lab instances one team may run at the same time.
    max_instances = models.PositiveIntegerField(default=1)
    # Teams may open a lab's solution themselves, and then earn no more points on it.
    solutions_on_demand = models.BooleanField(default=False)
    # The public leaderboard freezes once this share of the timer is used (null: never).
    freeze_percent = models.PositiveIntegerField(null=True, blank=True, default=90)
    # Set while the session goes on behind a frozen leaderboard: nothing later is shown on it.
    leaderboard_frozen_at = models.DateTimeField(null=True, blank=True)
    # Scoreboard snapshot taken at the end of the session.
    frozen_scoreboard = models.JSONField(null=True, blank=True)

    def __str__(self) -> str:
        return f"Event ({self.state})"

    def save(self, *args, **kwargs) -> None:
        """Always save as the single row."""
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> Event:
        """Return the singleton, creating it on first use."""
        event, _ = cls.objects.get_or_create(pk=1)
        return event


class RateLimitHit(models.Model):
    """One counted action for a rate limit (join-code guesses, team creation, instance cooldowns).

    Stored in the database so that every Gunicorn worker sees the same counters.
    """

    scope = models.CharField(max_length=32)
    key = models.CharField(max_length=128)
    created_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["scope", "key", "created_at"])]

    def __str__(self) -> str:
        return f"{self.scope}:{self.key} at {self.created_at}"
