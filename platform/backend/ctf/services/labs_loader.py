"""Load lab definitions from ``labs/<slug>/lab.toml`` (format in docs/contracts.md) and read lab sources.

``sync_labs`` validates every lab first and changes nothing if any file is malformed. On the first
load a lab's ``enabled`` is set from ``session1``; later loads keep the facilitator's value.
"""

import datetime as dt
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from ctf.models import FixOption, Lab, Stage, Task
from ctf.services import answers

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
STAGE_KEY_RE = re.compile(r"^[a-z0-9_]+$")
DIFFICULTIES = ("easy", "medium", "hard", "insane")
FORMATS = ("guided", "chained")
# Files that hold answers must never be shown in the source browser.
FORBIDDEN_SOURCES = {"lab.toml", "solve.py"}
MAX_SOURCE_BYTES = 256 * 1024

_LAB_KEYS = {
    "slug", "number", "title", "category", "tag", "difficulty", "format", "session1",
    "lifetime_minutes", "description", "source", "solution", "takeaway", "stages", "commits",
    "advisories",
}  # fmt: skip
_STAGE_KEYS = {"key", "title", "hint", "questions", "fixes"}
_QUESTION_KEYS = {"prompt", "answer_type", "answers", "format_hint", "hint"}
_FIX_KEYS = {"prompt", "explanation", "options"}
_OPTION_KEYS = {"diff", "correct", "why"}
_COMMIT_KEYS = {"hash", "author", "date", "message", "diff"}
_ADVISORY_KEYS = {"id", "package", "severity", "affected", "fixed", "title", "published", "body"}
COMMIT_HASH_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SEVERITIES = ("low", "medium", "high", "critical")

_LANGUAGES = {
    ".py": "python", ".html": "markup", ".htm": "markup", ".xml": "markup", ".svg": "markup",
    ".vue": "markup", ".js": "javascript", ".mjs": "javascript", ".ts": "typescript", ".css": "css",
    ".json": "json", ".toml": "toml", ".yml": "yaml", ".yaml": "yaml", ".sql": "sql",
    ".md": "markdown", ".sh": "bash", ".ini": "ini", ".cfg": "ini", ".txt": "plaintext",
}  # fmt: skip


class LabConfigError(ValueError):
    """A lab.toml is malformed. The message names the file and the field."""

    def __init__(self, path: Path | str, field_name: str, message: str) -> None:
        self.path = str(path)
        self.field = field_name
        super().__init__(f"{path}: {field_name}: {message}")


@dataclass(frozen=True)
class OptionSpec:
    """One diff of a fix question."""

    diff: str
    correct: bool
    why: str


@dataclass(frozen=True)
class FixSpec:
    """A fix question with exactly four options."""

    prompt: str
    explanation: str
    options: list[OptionSpec]


@dataclass(frozen=True)
class QuestionSpec:
    """A guiding question."""

    prompt: str
    answer_type: str
    answers: list[str]
    format_hint: str
    # Optional hint for this question (empty: none).
    hint: str = ""


@dataclass(frozen=True)
class StageSpec:
    """A stage: its flag, hint, questions and fixes."""

    key: str
    title: str
    hint: str
    questions: list[QuestionSpec] = field(default_factory=list)
    fixes: list[FixSpec] = field(default_factory=list)


@dataclass(frozen=True)
class CommitSpec:
    """One commit of a lab's repository history (``[[commits]]``, newest first).

    ``date`` is normalised to ISO-8601 UTC (``2026-03-02T09:14:00+00:00``).
    """

    hash: str
    author: str
    date: str
    message: str
    diff: str


@dataclass(frozen=True)
class AdvisorySpec:
    """One security advisory of a lab (``[[advisories]]``). ``published`` is an ISO date."""

    id: str
    package: str
    severity: str
    affected: str
    fixed: str
    title: str
    published: str
    body: str


@dataclass(frozen=True)
class LabSpec:
    """A parsed and validated lab.toml."""

    slug: str
    number: int
    title: str
    category: str
    tag: str
    difficulty: str
    format: str
    session1: bool
    lifetime_minutes: int | None
    description: str
    source: list[str]
    solution: str
    # Markdown: lessons learned, shown with the solution (empty: none).
    takeaway: str
    stages: list[StageSpec]
    path: Path
    commits: list[CommitSpec] = field(default_factory=list)
    advisories: list[AdvisorySpec] = field(default_factory=list)


@dataclass(frozen=True)
class SyncReport:
    """What ``sync_labs`` did."""

    created: list[str]
    updated: list[str]
    missing: list[str]


@dataclass(frozen=True)
class SourceFile:
    """A file of a lab's source browser (maps to ``SourceFile``)."""

    path: str
    content: str
    language: str


class _Reader:
    """Typed access to a TOML table with errors naming the file and the field."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def error(self, name: str, message: str) -> LabConfigError:
        return LabConfigError(self.path, name, message)

    def check_keys(self, table: Any, allowed: set[str], prefix: str) -> dict:
        if not isinstance(table, dict):
            raise self.error(prefix or "(root)", "must be a table")
        unknown = sorted(set(table) - allowed)
        if unknown:
            raise self.error(f"{prefix}{'.' if prefix else ''}{unknown[0]}", "unknown field")
        return table

    def get(self, table: dict, key: str, kind: type, prefix: str, *, required: bool = True, default: Any = None):
        name = f"{prefix}.{key}" if prefix else key
        if key not in table:
            if required:
                raise self.error(name, "missing")
            return default
        value = table[key]
        if (kind is int and isinstance(value, bool)) or not isinstance(value, kind):
            raise self.error(name, f"must be of type {kind.__name__}")
        return value

    def text(self, table: dict, key: str, prefix: str, *, required: bool = True, allow_empty: bool = False) -> str:
        value = self.get(table, key, str, prefix, required=required, default="")
        if required and not allow_empty and not value.strip():
            raise self.error(f"{prefix}.{key}" if prefix else key, "must not be empty")
        return value

    def str_list(self, table: dict, key: str, prefix: str) -> list[str]:
        name = f"{prefix}.{key}" if prefix else key
        value = self.get(table, key, list, prefix)
        if not value:
            raise self.error(name, "must not be empty")
        for index, item in enumerate(value):
            if not isinstance(item, str) or not item.strip():
                raise self.error(f"{name}[{index}]", "must be a non-empty string")
        return value

    def tables(self, table: dict, key: str, prefix: str, *, required: bool = True) -> list[dict]:
        name = f"{prefix}.{key}" if prefix else key
        value = self.get(table, key, list, prefix, required=required, default=[])
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                raise self.error(f"{name}[{index}]", "must be a table")
        return value


def parse_lab_toml(path: Path) -> LabSpec:
    """Parse and validate one lab.toml. Raises LabConfigError naming the file and field."""
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LabConfigError(path, "(file)", "not found") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise LabConfigError(path, "(syntax)", str(exc)) from None
    r = _Reader(path)
    r.check_keys(data, _LAB_KEYS, "")

    slug = r.text(data, "slug", "")
    if not SLUG_RE.match(slug):
        raise r.error("slug", "must match [a-z0-9-]+")
    if slug != path.parent.name:
        raise r.error("slug", f"must equal the folder name {path.parent.name!r}")
    number = r.get(data, "number", int, "")
    if number < 1:
        raise r.error("number", "must be a positive integer")
    difficulty = r.text(data, "difficulty", "")
    if difficulty not in DIFFICULTIES:
        raise r.error("difficulty", f"must be one of {', '.join(DIFFICULTIES)}")
    lab_format = r.text(data, "format", "")
    if lab_format not in FORMATS:
        raise r.error("format", f"must be one of {', '.join(FORMATS)}")
    lifetime = r.get(data, "lifetime_minutes", int, "", required=False)
    if lifetime is not None and not 1 <= lifetime <= 240:
        raise r.error("lifetime_minutes", "must be 1 to 240")

    return LabSpec(
        slug=slug,
        number=number,
        title=r.text(data, "title", ""),
        category=r.text(data, "category", ""),
        tag=r.text(data, "tag", ""),
        difficulty=difficulty,
        format=lab_format,
        session1=r.get(data, "session1", bool, ""),
        lifetime_minutes=lifetime,
        description=r.text(data, "description", ""),
        source=_parse_sources(r, data, path.parent),
        solution=r.text(data, "solution", "", required=False),
        takeaway=r.text(data, "takeaway", "", required=False),
        stages=_parse_stages(r, data, lab_format),
        path=path.parent,
        commits=_parse_commits(r, data),
        advisories=_parse_advisories(r, data),
    )


def _parse_sources(r: _Reader, data: dict, lab_root: Path) -> list[str]:
    sources = r.str_list(data, "source", "")
    root = lab_root.resolve()
    seen: set[str] = set()
    for index, item in enumerate(sources):
        name = f"source[{index}]"
        pure = PurePosixPath(item)
        if "\\" in item or pure.is_absolute() or ".." in pure.parts or item != str(pure):
            raise r.error(name, f"{item!r} must be a plain relative path inside the lab folder")
        if pure.name in FORBIDDEN_SOURCES:
            raise r.error(name, f"{item!r} contains answers and must not be shown")
        if item in seen:
            raise r.error(name, f"{item!r} is listed twice")
        seen.add(item)
        target = (root / item).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise r.error(name, f"{item!r} is not a file inside the lab folder")
    return sources


def _parse_stages(r: _Reader, data: dict, lab_format: str) -> list[StageSpec]:
    raw = r.tables(data, "stages", "")
    if lab_format == "guided" and len(raw) != 1:
        raise r.error("stages", "a guided lab has exactly one stage")
    if not raw:
        raise r.error("stages", "a chained lab needs at least one stage")
    stages = []
    keys: set[str] = set()
    for index, table in enumerate(raw):
        prefix = f"stages[{index}]"
        r.check_keys(table, _STAGE_KEYS, prefix)
        key = r.text(table, "key", prefix)
        if not STAGE_KEY_RE.match(key):
            raise r.error(f"{prefix}.key", "must match [a-z0-9_]+")
        if lab_format == "guided" and key != "main":
            raise r.error(f"{prefix}.key", 'must be "main" for a guided lab')
        if key in keys:
            raise r.error(f"{prefix}.key", f"duplicate stage key {key!r}")
        keys.add(key)
        questions = [
            _parse_question(r, q, f"{prefix}.questions[{i}]")
            for i, q in enumerate(r.tables(table, "questions", prefix, required=False))
        ]
        if lab_format == "guided" and not 1 <= len(questions) <= 4:
            raise r.error(f"{prefix}.questions", "a guided lab has 1 to 4 questions")
        if lab_format == "chained" and questions:
            raise r.error(f"{prefix}.questions", "a chained lab has no questions")
        fixes = [
            _parse_fix(r, f, f"{prefix}.fixes[{i}]")
            for i, f in enumerate(r.tables(table, "fixes", prefix, required=False))
        ]
        stages.append(StageSpec(key, r.text(table, "title", prefix), r.text(table, "hint", prefix), questions, fixes))
    return stages


def _parse_question(r: _Reader, table: dict, prefix: str) -> QuestionSpec:
    r.check_keys(table, _QUESTION_KEYS, prefix)
    answer_type = r.text(table, "answer_type", prefix)
    if answer_type not in answers.ANSWER_TYPES:
        raise r.error(f"{prefix}.answer_type", f"must be one of {', '.join(answers.ANSWER_TYPES)}")
    accepted = r.str_list(table, "answers", prefix)
    for index, item in enumerate(accepted):
        if answer_type == "regex" and (problem := answers.validate_regex(item)):
            raise r.error(f"{prefix}.answers[{index}]", f"invalid regex: {problem}")
        if answer_type != "regex" and not answers.canonical(answer_type, item):
            raise r.error(f"{prefix}.answers[{index}]", "is empty after normalisation")
    return QuestionSpec(
        r.text(table, "prompt", prefix),
        answer_type,
        accepted,
        r.text(table, "format_hint", prefix),
        r.text(table, "hint", prefix, required=False),
    )


def _parse_fix(r: _Reader, table: dict, prefix: str) -> FixSpec:
    r.check_keys(table, _FIX_KEYS, prefix)
    options = []
    for index, option in enumerate(r.tables(table, "options", prefix)):
        name = f"{prefix}.options[{index}]"
        r.check_keys(option, _OPTION_KEYS, name)
        options.append(
            OptionSpec(r.text(option, "diff", name), r.get(option, "correct", bool, name), r.text(option, "why", name))
        )
    if len(options) != 4:
        raise r.error(f"{prefix}.options", "a fix question has exactly four options")
    if sum(option.correct for option in options) != 1:
        raise r.error(f"{prefix}.options", "exactly one option must be correct")
    return FixSpec(r.text(table, "prompt", prefix), r.text(table, "explanation", prefix), options)


def _parse_commits(r: _Reader, data: dict) -> list[CommitSpec]:
    commits = []
    hashes: set[str] = set()
    for index, table in enumerate(r.tables(data, "commits", "", required=False)):
        prefix = f"commits[{index}]"
        r.check_keys(table, _COMMIT_KEYS, prefix)
        commit_hash = r.text(table, "hash", prefix)
        if not COMMIT_HASH_RE.match(commit_hash):
            raise r.error(f"{prefix}.hash", "must be 7 to 40 hex characters")
        if commit_hash.lower() in hashes:
            raise r.error(f"{prefix}.hash", f"duplicate commit hash {commit_hash!r}")
        hashes.add(commit_hash.lower())
        commits.append(
            CommitSpec(
                hash=commit_hash,
                author=r.text(table, "author", prefix),
                date=_utc_datetime(r, table, prefix),
                message=r.text(table, "message", prefix),
                diff=r.text(table, "diff", prefix),
            )
        )
    return commits


def _utc_datetime(r: _Reader, table: dict, prefix: str) -> str:
    """Read ``date``: an ISO-8601 UTC string (or a TOML offset date-time), returned normalised."""
    name = f"{prefix}.date"
    if "date" not in table:
        raise r.error(name, "missing")
    value = table["date"]
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value.strip())
        except ValueError:
            raise r.error(name, "must be an ISO-8601 date and time, for example 2026-03-02T09:14:00Z") from None
    if not isinstance(value, dt.datetime):
        raise r.error(name, "must be an ISO-8601 date and time, for example 2026-03-02T09:14:00Z")
    if value.tzinfo is None or value.utcoffset() != dt.timedelta(0):
        raise r.error(name, "must be in UTC (end with Z or +00:00)")
    return value.astimezone(dt.UTC).isoformat()


def _iso_date(r: _Reader, table: dict, prefix: str) -> str:
    """Read ``published``: an ISO date string (or a TOML local date), returned as YYYY-MM-DD."""
    name = f"{prefix}.published"
    if "published" not in table:
        raise r.error(name, "missing")
    value = table["published"]
    if isinstance(value, str) and ISO_DATE_RE.match(value.strip()):
        try:
            value = dt.date.fromisoformat(value.strip())
        except ValueError:
            pass
    if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
        raise r.error(name, "must be an ISO date, for example 2026-02-10")
    return value.isoformat()


def _parse_advisories(r: _Reader, data: dict) -> list[AdvisorySpec]:
    advisories = []
    ids: set[str] = set()
    for index, table in enumerate(r.tables(data, "advisories", "", required=False)):
        prefix = f"advisories[{index}]"
        r.check_keys(table, _ADVISORY_KEYS, prefix)
        advisory_id = r.text(table, "id", prefix)
        if advisory_id in ids:
            raise r.error(f"{prefix}.id", f"duplicate advisory id {advisory_id!r}")
        ids.add(advisory_id)
        severity = r.text(table, "severity", prefix)
        if severity not in SEVERITIES:
            raise r.error(f"{prefix}.severity", f"must be one of {', '.join(SEVERITIES)}")
        advisories.append(
            AdvisorySpec(
                id=advisory_id,
                package=r.text(table, "package", prefix),
                severity=severity,
                affected=r.text(table, "affected", prefix),
                fixed=r.text(table, "fixed", prefix),
                title=r.text(table, "title", prefix),
                published=_iso_date(r, table, prefix),
                body=r.text(table, "body", prefix),
            )
        )
    return advisories


def labs_dir() -> Path:
    """Return the configured labs folder (setting ``LABS_DIR``)."""
    return Path(settings.LABS_DIR)


def discover(root: Path | None = None) -> list[Path]:
    """Return the lab.toml files under the labs folder (folders starting with _ or . are skipped)."""
    root = Path(root or labs_dir())
    if not root.is_dir():
        return []
    return sorted(
        child / "lab.toml"
        for child in root.iterdir()
        if child.is_dir() and not child.name.startswith(("_", ".")) and (child / "lab.toml").is_file()
    )


def load_specs(root: Path | None = None) -> list[LabSpec]:
    """Parse every lab under the labs folder. Raises LabConfigError on the first malformed file."""
    specs = [parse_lab_toml(path) for path in discover(root)]
    numbers: dict[int, str] = {}
    for spec in specs:
        if spec.number in numbers:
            raise LabConfigError(
                spec.path / "lab.toml", "number", f"{spec.number} is also used by {numbers[spec.number]}"
            )
        numbers[spec.number] = spec.slug
    return specs


def sync_labs(root: Path | None = None) -> SyncReport:
    """Validate all labs, then upsert Lab, Stage, Task and FixOption rows in one transaction.

    Labs that disappeared from disk are kept (scores stay) but marked ``present=False``.
    Stages and tasks removed from a lab.toml are deleted with their completions.
    """
    specs = load_specs(root)
    created, updated = [], []
    with transaction.atomic():
        # Free the numbers first so that renumbering labs cannot hit the unique constraint.
        # A lab missing from disk whose number is reused by another lab is moved out of the way too.
        slugs = [spec.slug for spec in specs]
        numbers = [spec.number for spec in specs]
        for lab in Lab.objects.filter(Q(slug__in=slugs) | Q(number__in=numbers)):
            lab.number = 100000 + lab.pk
            lab.save(update_fields=["number"])
        for spec in specs:
            (created if _upsert_lab(spec) else updated).append(spec.slug)
        missing = list(Lab.objects.exclude(slug__in=slugs).values_list("slug", flat=True))
        Lab.objects.exclude(slug__in=slugs).update(present=False)
    return SyncReport(created=created, updated=updated, missing=missing)


def _upsert_lab(spec: LabSpec) -> bool:
    fields = {
        "number": spec.number,
        "title": spec.title,
        "category": spec.category,
        "tag": spec.tag,
        "difficulty": spec.difficulty,
        "format": spec.format,
        "session1": spec.session1,
        "lifetime_minutes": spec.lifetime_minutes,
        "description": spec.description,
        "solution": spec.solution,
        "takeaway": spec.takeaway,
        "source_files": spec.source,
        "commits": [asdict(commit) for commit in spec.commits],
        "advisories": [asdict(advisory) for advisory in spec.advisories],
        "present": True,
    }
    lab, created = Lab.objects.update_or_create(
        slug=spec.slug, defaults=fields, create_defaults={**fields, "enabled": spec.session1}
    )
    for order, stage_spec in enumerate(spec.stages):
        stage, _ = Stage.objects.update_or_create(
            lab=lab, key=stage_spec.key, defaults={"order": order, "title": stage_spec.title, "hint": stage_spec.hint}
        )
        _upsert_tasks(stage, stage_spec)
    lab.stages.exclude(key__in=[s.key for s in spec.stages]).delete()
    return created


def _upsert_tasks(stage: Stage, spec: StageSpec) -> None:
    keys = []
    order = 0
    for index, question in enumerate(spec.questions, start=1):
        keys.append(f"q{index}")
        Task.objects.update_or_create(
            stage=stage,
            key=f"q{index}",
            defaults={
                "kind": Task.Kind.QUESTION,
                "order": order,
                "prompt": question.prompt,
                "answer_type": question.answer_type,
                "accepted_answers": question.answers,
                "format_hint": question.format_hint,
                "hint": question.hint,
                "explanation": "",
            },
        )
        order += 1
    keys.append("flag")
    Task.objects.update_or_create(
        stage=stage,
        key="flag",
        defaults={
            "kind": Task.Kind.FLAG,
            "order": order,
            "prompt": f"Flag: {spec.title}",
            "answer_type": "",
            "accepted_answers": [],
            "format_hint": "FLAG{...}",
            "hint": spec.hint,
            "explanation": "",
        },
    )
    order += 1
    for index, fix in enumerate(spec.fixes, start=1):
        keys.append(f"fix{index}")
        task, _ = Task.objects.update_or_create(
            stage=stage,
            key=f"fix{index}",
            defaults={
                "kind": Task.Kind.FIX,
                "order": order,
                "prompt": fix.prompt,
                "answer_type": "",
                "accepted_answers": [],
                "format_hint": "",
                "hint": "",
                "explanation": fix.explanation,
            },
        )
        order += 1
        for option_order, option in enumerate(fix.options):
            FixOption.objects.update_or_create(
                task=task,
                order=option_order,
                defaults={"diff": option.diff, "correct": option.correct, "why": option.why},
            )
        task.options.filter(order__gte=len(fix.options)).delete()
    stage.tasks.exclude(key__in=keys).delete()


def lab_root(lab: Lab) -> Path:
    """Return the resolved folder of a lab."""
    return (labs_dir() / lab.slug).resolve()


def language_for(path: str) -> str:
    """Return the Prism language id for a file name."""
    name = PurePosixPath(path).name
    if name == "Dockerfile" or name.startswith("Dockerfile."):
        return "docker"
    return _LANGUAGES.get(PurePosixPath(path).suffix.lower(), "plaintext")


def read_source_file(lab: Lab, path: str) -> SourceFile | None:
    """Return one file of a lab's source browser, or None.

    Only paths listed in the lab's ``source`` are served, and never a file outside the lab folder
    (``..``, absolute paths and symlinks pointing out are refused).
    """
    if path not in (lab.source_files or []) or not SLUG_RE.match(lab.slug):
        return None
    root = lab_root(lab)
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    if target.name in FORBIDDEN_SOURCES or target.stat().st_size > MAX_SOURCE_BYTES:
        return None
    content = target.read_text(encoding="utf-8", errors="replace")
    return SourceFile(path=path, content=content, language=language_for(path))


def source_files(lab: Lab) -> list[SourceFile]:
    """Return every readable file listed in the lab's ``source``, in order."""
    return [f for path in lab.source_files or [] if (f := read_source_file(lab, path)) is not None]
