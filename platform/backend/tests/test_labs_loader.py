import shutil
import tomllib
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from ctf.models import Completion, FixOption, Lab, Stage, Task
from ctf.services import labs_loader
from ctf.services.labs_loader import LabConfigError
from tests.conftest import FIXTURE_LABS


@pytest.fixture
def labs_copy(tmp_path, settings) -> Path:
    """A writable copy of the fixture labs, set as LABS_DIR."""
    root = tmp_path / "labs"
    shutil.copytree(FIXTURE_LABS, root)
    settings.LABS_DIR = root
    return root


def edit_toml(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, old
    path.write_text(text.replace(old, new, 1))


def test_parse_guided_fixture():
    spec = labs_loader.parse_lab_toml(FIXTURE_LABS / "guided-demo" / "lab.toml")
    assert spec.slug == "guided-demo"
    assert spec.format == "guided"
    assert spec.session1 is True
    assert spec.source == ["shop/views.py", "shop/templates/shop/index.html"]
    assert len(spec.stages) == 1
    assert [q.answer_type for q in spec.stages[0].questions] == ["identifier", "identifier", "number"]
    assert len(spec.stages[0].fixes[0].options) == 4


def test_discover_skips_underscore_folders():
    names = [p.parent.name for p in labs_loader.discover(FIXTURE_LABS)]
    assert names == ["chained-demo", "guided-demo"]


def test_discover_missing_folder(tmp_path):
    assert labs_loader.discover(tmp_path / "nope") == []


@pytest.mark.django_db
def test_sync_creates_rows():
    report = labs_loader.sync_labs(FIXTURE_LABS)
    assert sorted(report.created) == ["chained-demo", "guided-demo"]
    assert report.updated == []
    guided = Lab.objects.get(slug="guided-demo")
    chained = Lab.objects.get(slug="chained-demo")
    assert guided.enabled is True  # session1
    assert chained.enabled is False
    assert guided.lifetime_minutes == 15
    assert [t.key for t in Task.objects.filter(stage__lab=guided)] == ["q1", "q2", "q3", "flag", "fix1"]
    assert [s.key for s in chained.stages.all()] == ["log", "idor", "admin"]
    assert Task.objects.filter(stage__lab=chained, kind="flag").count() == 3
    assert Task.objects.filter(stage__lab=chained, kind="question").count() == 0
    fix = Task.objects.get(stage__lab=chained, kind="fix")
    assert fix.stage.key == "log"
    assert FixOption.objects.filter(task=fix).count() == 4
    assert FixOption.objects.filter(task=fix, correct=True).count() == 1
    q1 = Task.objects.get(stage__lab=guided, key="q1")
    assert q1.accepted_answers == ["price"]
    assert q1.format_hint == "A field name"


@pytest.mark.django_db
def test_resync_keeps_enabled_and_ids(labs_copy):
    labs_loader.sync_labs(labs_copy)
    guided = Lab.objects.get(slug="guided-demo")
    guided.enabled = False
    guided.save()
    chained = Lab.objects.get(slug="chained-demo")
    chained.enabled = True
    chained.save()
    q1 = Task.objects.get(stage__lab=guided, key="q1")

    edit_toml(labs_copy / "guided-demo" / "lab.toml", 'title = "Price tag"', 'title = "Price tag 2"')
    report = labs_loader.sync_labs(labs_copy)

    assert report.created == []
    guided.refresh_from_db()
    chained.refresh_from_db()
    assert guided.title == "Price tag 2"
    assert guided.enabled is False
    assert chained.enabled is True
    assert Task.objects.get(stage__lab=guided, key="q1").pk == q1.pk


@pytest.mark.django_db
def test_resync_removes_stage_and_marks_missing_lab(labs_copy, make_team):
    labs_loader.sync_labs(labs_copy)
    team = make_team("A")
    flag_task = Task.objects.get(stage__lab__slug="chained-demo", stage__key="admin", kind="flag")
    Completion.objects.create(team=team, task=flag_task, created_at="2026-01-01T00:00:00Z")

    path = labs_copy / "chained-demo" / "lab.toml"
    text = path.read_text()
    path.write_text(text[: text.index('[[stages]]\nkey = "admin"')])
    shutil.rmtree(labs_copy / "guided-demo")
    report = labs_loader.sync_labs(labs_copy)

    assert report.missing == ["guided-demo"]
    assert Lab.objects.get(slug="guided-demo").present is False
    assert not Stage.objects.filter(lab__slug="chained-demo", key="admin").exists()
    assert not Completion.objects.exists()


@pytest.mark.django_db
def test_renumbering_labs_swaps_numbers(labs_copy):
    labs_loader.sync_labs(labs_copy)
    edit_toml(labs_copy / "guided-demo" / "lab.toml", "number = 1", "number = 23")
    edit_toml(labs_copy / "chained-demo" / "lab.toml", "number = 23", "number = 1")
    labs_loader.sync_labs(labs_copy)
    assert Lab.objects.get(slug="guided-demo").number == 23
    assert Lab.objects.get(slug="chained-demo").number == 1


@pytest.mark.django_db
def test_sync_is_all_or_nothing(labs_copy):
    edit_toml(labs_copy / "guided-demo" / "lab.toml", 'difficulty = "easy"', 'difficulty = "trivial"')
    with pytest.raises(LabConfigError):
        labs_loader.sync_labs(labs_copy)
    assert not Lab.objects.exists()


@pytest.mark.django_db
def test_duplicate_numbers_rejected(labs_copy):
    edit_toml(labs_copy / "chained-demo" / "lab.toml", "number = 23", "number = 1")
    with pytest.raises(LabConfigError, match="number"):
        labs_loader.sync_labs(labs_copy)


GUIDED = "guided-demo/lab.toml"
CHAINED = "chained-demo/lab.toml"


@pytest.mark.parametrize(
    ("file", "old", "new", "field"),
    [
        (GUIDED, 'slug = "guided-demo"', 'slug = "Guided_Demo"', "slug"),
        (GUIDED, 'slug = "guided-demo"', 'slug = "other"', "slug"),
        (GUIDED, "number = 1", 'number = "1"', "number"),
        (GUIDED, "number = 1", "number = true", "number"),
        (GUIDED, "number = 1", "number = 0", "number"),
        (GUIDED, 'title = "Price tag"\n', "", "title"),
        (GUIDED, 'title = "Price tag"', 'title = "  "', "title"),
        (GUIDED, 'difficulty = "easy"', 'difficulty = "trivial"', "difficulty"),
        (GUIDED, 'format = "guided"', 'format = "ctf"', "format"),
        (GUIDED, "session1 = true", 'session1 = "yes"', "session1"),
        (GUIDED, "lifetime_minutes = 15", "lifetime_minutes = 0", "lifetime_minutes"),
        (GUIDED, 'tag = "Trusting client input"', 'tag = "x"\ncolour = "red"', "colour"),
        (GUIDED, '"shop/views.py",', '"../chained-demo/app/views.py",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"/etc/passwd",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"shop/missing.py",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"solve.py",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"lab.toml",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"shop/templates/shop/index.html",', "source[1]"),
        (GUIDED, '"shop/views.py",', '"shop\\\\views.py",', "source[0]"),
        (GUIDED, '"shop/views.py",', '"./shop/views.py",', "source[0]"),
        (GUIDED, 'source = ["shop/views.py", "shop/templates/shop/index.html"]', "source = []", "source"),
        (GUIDED, 'key = "main"', 'key = "first"', "stages[0].key"),
        (GUIDED, 'hint = "Look at the hidden fields."', 'hint = ""', "stages[0].hint"),
        (GUIDED, 'answer_type = "identifier"', 'answer_type = "fuzzy"', "stages[0].questions[0].answer_type"),
        (GUIDED, 'answers = ["price"]', "answers = []", "stages[0].questions[0].answers"),
        (GUIDED, 'answers = ["price"]', "answers = [1]", "stages[0].questions[0].answers[0]"),
        (GUIDED, 'answers = ["price"]', 'answers = ["\\"\\""]', "stages[0].questions[0].answers[0]"),
        (GUIDED, 'format_hint = "A field name"\n', "", "stages[0].questions[0].format_hint"),
        (GUIDED, "correct = true", "correct = false", "stages[0].fixes[0].options"),
        (GUIDED, "correct = false", "correct = true", "stages[0].fixes[0].options"),
        (GUIDED, "correct = true", 'correct = "true"', "stages[0].fixes[0].options[0].correct"),
        (GUIDED, 'why = "Zero is still accepted."', 'why = "x"\nextra = 1', "stages[0].fixes[0].options[1].extra"),
        (GUIDED, 'explanation = "Look the price up on the server."\n', "", "stages[0].fixes[0].explanation"),
        (CHAINED, 'key = "idor"', 'key = "log"', "stages[1].key"),
        (CHAINED, 'key = "idor"', 'key = "Idor"', "stages[1].key"),
    ],
)
def test_malformed_files_name_file_and_field(labs_copy, file, old, new, field):
    path = labs_copy / file
    edit_toml(path, old, new)
    with pytest.raises(LabConfigError) as info:
        labs_loader.parse_lab_toml(path)
    assert info.value.path == str(path)
    assert info.value.field.startswith(field), info.value
    assert str(path) in str(info.value)


def test_guided_needs_questions_and_one_stage(labs_copy):
    path = labs_copy / GUIDED
    data = path.read_text()
    start = data.index("  [[stages.questions]]")
    end = data.index("  [[stages.fixes]]")
    path.write_text(data[:start] + data[end:])
    with pytest.raises(LabConfigError, match="1 to 4 questions"):
        labs_loader.parse_lab_toml(path)

    path.write_text(data + '\n[[stages]]\nkey = "main2"\ntitle = "t"\nhint = "h"\n')
    with pytest.raises(LabConfigError, match="exactly one stage"):
        labs_loader.parse_lab_toml(path)


def test_guided_with_five_questions_rejected(labs_copy):
    path = labs_copy / GUIDED
    data = path.read_text()
    start = data.index("  [[stages.questions]]")
    block = data[start : data.index("  [[stages.questions]]", start + 1)]
    path.write_text(data[:start] + block * 2 + data[start:])
    assert len(tomllib.loads(path.read_text())["stages"][0]["questions"]) == 5
    with pytest.raises(LabConfigError, match="1 to 4 questions"):
        labs_loader.parse_lab_toml(path)


def test_chained_questions_rejected(labs_copy):
    path = labs_copy / CHAINED
    edit_toml(
        path,
        'hint = "Ticket ids are sequential."',
        'hint = "x"\n[[stages.questions]]\nprompt = "p"\nanswer_type = "text"\nanswers = ["a"]\nformat_hint = "f"\n',
    )
    with pytest.raises(LabConfigError, match="no questions"):
        labs_loader.parse_lab_toml(path)


def test_fix_needs_four_options(labs_copy):
    path = labs_copy / CHAINED
    data = path.read_text()
    start = data.index('    [[stages.fixes.options]]\n    diff = "+log.level = DEBUG"')
    end = data.index('why = "Makes it worse."\n') + len('why = "Makes it worse."\n')
    path.write_text(data[:start] + data[end:])
    with pytest.raises(LabConfigError, match="exactly four options"):
        labs_loader.parse_lab_toml(path)


def test_invalid_regex_rejected(labs_copy):
    path = labs_copy / GUIDED
    edit_toml(path, 'answer_type = "number"\n  answers = ["400"]', "answer_type = \"regex\"\n  answers = ['(']")
    with pytest.raises(LabConfigError, match="invalid regex"):
        labs_loader.parse_lab_toml(path)


def test_syntax_error_and_missing_file(labs_copy):
    path = labs_copy / GUIDED
    path.write_text("slug = ")
    with pytest.raises(LabConfigError, match="syntax"):
        labs_loader.parse_lab_toml(path)
    with pytest.raises(LabConfigError, match="not found"):
        labs_loader.parse_lab_toml(labs_copy / "nope" / "lab.toml")


def test_source_symlink_outside_rejected(labs_copy, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    (labs_copy / "guided-demo" / "shop" / "link.py").symlink_to(outside)
    edit_toml(labs_copy / GUIDED, '"shop/views.py",', '"shop/link.py",')
    with pytest.raises(LabConfigError, match="source"):
        labs_loader.parse_lab_toml(labs_copy / GUIDED)


# ---- Source browser ----


@pytest.mark.django_db
def test_source_files_in_order_with_language(labs_copy):
    labs_loader.sync_labs(labs_copy)
    lab = Lab.objects.get(slug="guided-demo")
    files = labs_loader.source_files(lab)
    assert [(f.path, f.language) for f in files] == [
        ("shop/views.py", "python"),
        ("shop/templates/shop/index.html", "markup"),
    ]
    assert "request.POST" in files[0].content


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "notes.txt",
        "solve.py",
        "lab.toml",
        "../chained-demo/app/views.py",
        "shop/../notes.txt",
        "/etc/passwd",
        "shop/views.py/",
        "",
    ],
)
def test_read_source_only_listed_paths(labs_copy, path):
    labs_loader.sync_labs(labs_copy)
    lab = Lab.objects.get(slug="guided-demo")
    assert labs_loader.read_source_file(lab, path) is None


@pytest.mark.django_db
def test_read_source_refuses_escape_even_if_listed(labs_copy, tmp_path):
    """A tampered source list (for example through the admin) still cannot leave the lab folder."""
    labs_loader.sync_labs(labs_copy)
    lab = Lab.objects.get(slug="guided-demo")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    (labs_copy / "guided-demo" / "escape.py").symlink_to(outside)
    lab.source_files = ["../chained-demo/app/views.py", "/etc/passwd", "escape.py", "solve.py", "shop/views.py"]
    lab.save()
    for path in lab.source_files[:-1]:
        assert labs_loader.read_source_file(lab, path) is None, path
    assert [f.path for f in labs_loader.source_files(lab)] == ["shop/views.py"]


@pytest.mark.django_db
def test_read_source_refuses_bad_slug(labs_copy):
    labs_loader.sync_labs(labs_copy)
    lab = Lab.objects.get(slug="guided-demo")
    lab.slug = ".."
    assert labs_loader.read_source_file(lab, "shop/views.py") is None


@pytest.mark.django_db
def test_read_source_size_cap(labs_copy, monkeypatch):
    labs_loader.sync_labs(labs_copy)
    lab = Lab.objects.get(slug="guided-demo")
    monkeypatch.setattr(labs_loader, "MAX_SOURCE_BYTES", 10)
    assert labs_loader.read_source_file(lab, "shop/views.py") is None


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("a.py", "python"),
        ("t/x.HTML", "markup"),
        ("Dockerfile", "docker"),
        ("x.unknown", "plaintext"),
        ("a.js", "javascript"),
    ],
)
def test_language_for(path, language):
    assert labs_loader.language_for(path) == language


# ---- Management command ----


@pytest.mark.django_db
def test_sync_labs_command(capsys):
    call_command("sync_labs")
    out = capsys.readouterr().out
    assert "2 lab(s) loaded" in out
    assert Lab.objects.count() == 2


@pytest.mark.django_db
def test_sync_labs_command_reports_errors(labs_copy):
    edit_toml(labs_copy / GUIDED, 'format = "guided"', 'format = "ctf"')
    with pytest.raises(CommandError, match=r"guided-demo/lab.toml: format"):
        call_command("sync_labs", labs_dir=labs_copy)


# ---- [[commits]] and [[advisories]] (optional sections) ----


def test_commits_and_advisories_parsed_in_file_order():
    spec = labs_loader.parse_lab_toml(FIXTURE_LABS / "chained-demo" / "lab.toml")
    assert [c.hash for c in spec.commits] == ["9f3c2ab", "1b2c3d4e5f60718293a4b5c6d7e8f90123456789"]
    first = spec.commits[0]
    assert first.author == "Dana Reyes <dana@shop.test>"
    assert first.date == "2026-03-02T09:14:00+00:00"
    assert first.message == "Load the signing key from settings"
    assert first.diff.startswith("--- a/app/views.py\n")
    assert spec.commits[1].message == "Initial import\n\nHelpdesk prototype."
    [advisory] = spec.advisories
    assert (advisory.id, advisory.package, advisory.severity) == ("ACME-2026-0007", "acme-auth", "high")
    assert (advisory.affected, advisory.fixed, advisory.published) == ("<1.4.2", "1.4.2", "2026-02-10")
    assert advisory.title == "Authentication bypass in token check"
    assert "**signature**" in advisory.body


def test_sections_are_optional():
    spec = labs_loader.parse_lab_toml(FIXTURE_LABS / "guided-demo" / "lab.toml")
    assert spec.commits == []
    assert spec.advisories == []


@pytest.mark.django_db
def test_sync_stores_commits_and_advisories(labs_copy):
    labs_loader.sync_labs(labs_copy)
    chained = Lab.objects.get(slug="chained-demo")
    assert [c["hash"] for c in chained.commits] == ["9f3c2ab", "1b2c3d4e5f60718293a4b5c6d7e8f90123456789"]
    assert chained.commits[0]["date"] == "2026-03-02T09:14:00+00:00"
    assert chained.advisories[0]["severity"] == "high"
    assert Lab.objects.get(slug="guided-demo").commits == []
    # Removing the sections on a later sync clears them.
    path = labs_copy / CHAINED
    path.write_text(path.read_text().split("\n[[commits]]")[0])
    labs_loader.sync_labs(labs_copy)
    chained.refresh_from_db()
    assert chained.commits == []
    assert chained.advisories == []


def test_toml_datetime_and_date_literals_accepted(labs_copy):
    path = labs_copy / CHAINED
    edit_toml(path, 'date = "2026-03-02T09:14:00Z"', "date = 2026-03-02T09:14:00Z")
    edit_toml(path, 'published = "2026-02-10"', "published = 2026-02-10")
    spec = labs_loader.parse_lab_toml(path)
    assert spec.commits[0].date == "2026-03-02T09:14:00+00:00"
    assert spec.advisories[0].published == "2026-02-10"


def test_commit_date_with_utc_offset_is_accepted(labs_copy):
    path = labs_copy / CHAINED
    edit_toml(path, 'date = "2026-03-02T09:14:00Z"', 'date = "2026-03-02T09:14:00+00:00"')
    assert labs_loader.parse_lab_toml(path).commits[0].date == "2026-03-02T09:14:00+00:00"


@pytest.mark.parametrize(
    ("old", "new", "field", "message"),
    [
        ('hash = "9f3c2ab"', 'hash = "9f3c2a"', "commits[0].hash", "7 to 40 hex"),
        ('hash = "9f3c2ab"', 'hash = "9f3c2ag"', "commits[0].hash", "7 to 40 hex"),
        ('hash = "9f3c2ab"', 'hash = "' + "a" * 41 + '"', "commits[0].hash", "7 to 40 hex"),
        ('hash = "9f3c2ab"', "hash = 9", "commits[0].hash", "type str"),
        (
            'hash = "9f3c2ab"',
            'hash = "1B2C3D4E5F60718293A4B5C6D7E8F90123456789"',
            "commits[1].hash",
            "duplicate",
        ),
        ('author = "Dana Reyes <dana@shop.test>"\n', "", "commits[0].author", "missing"),
        ('author = "Dana Reyes <dana@shop.test>"', 'author = ""', "commits[0].author", "empty"),
        ('date = "2026-03-02T09:14:00Z"', 'date = "2026-03-02T09:14:00"', "commits[0].date", "UTC"),
        ('date = "2026-03-02T09:14:00Z"', 'date = "2026-03-02T09:14:00+01:00"', "commits[0].date", "UTC"),
        ('date = "2026-03-02T09:14:00Z"', 'date = "yesterday"', "commits[0].date", "ISO-8601"),
        ('date = "2026-03-02T09:14:00Z"', "date = 2026-03-02", "commits[0].date", "ISO-8601"),
        ('date = "2026-03-02T09:14:00Z"\n', "", "commits[0].date", "missing"),
        ('message = "Load the signing key from settings"', 'message = " "', "commits[0].message", "empty"),
        (
            'message = "Load the signing key from settings"',
            'message = "x"\nbranch = "main"',
            "commits[0].branch",
            "unknown",
        ),
        ("diff = '''--- a/app/views.py", "patch = '''--- a/app/views.py", "commits[0].patch", "unknown"),
        ('id = "ACME-2026-0007"', 'id = ""', "advisories[0].id", "empty"),
        ('severity = "high"', 'severity = "severe"', "advisories[0].severity", "low, medium, high, critical"),
        ('severity = "high"', 'severity = "HIGH"', "advisories[0].severity", "low, medium"),
        ('affected = "<1.4.2"\n', "", "advisories[0].affected", "missing"),
        ('fixed = "1.4.2"', "fixed = 1.42", "advisories[0].fixed", "type str"),
        ('published = "2026-02-10"', 'published = "10/02/2026"', "advisories[0].published", "ISO date"),
        ('published = "2026-02-10"', 'published = "2026-02-30"', "advisories[0].published", "ISO date"),
        ('published = "2026-02-10"', "published = 2026-02-10T10:00:00Z", "advisories[0].published", "ISO date"),
        (
            'title = "Authentication bypass in token check"',
            'title = "x"\ncve = "CVE-1"',
            "advisories[0].cve",
            "unknown",
        ),
        ('fixed = "1.4.2"\n', "", "advisories[0].fixed", "missing"),
    ],
)
def test_malformed_commits_and_advisories(labs_copy, old, new, field, message):
    path = labs_copy / CHAINED
    edit_toml(path, old, new)
    with pytest.raises(LabConfigError) as info:
        labs_loader.parse_lab_toml(path)
    assert info.value.field == field, info.value
    assert message in str(info.value)
    assert str(path) in str(info.value)


def test_sections_must_be_arrays_of_tables(labs_copy):
    path = labs_copy / GUIDED
    original = path.read_text()
    path.write_text('commits = "none"\n' + original)
    with pytest.raises(LabConfigError, match="commits: must be of type list"):
        labs_loader.parse_lab_toml(path)
    path.write_text('advisories = ["ACME-1"]\n' + original)
    with pytest.raises(LabConfigError, match=r"advisories\[0\]: must be a table"):
        labs_loader.parse_lab_toml(path)


def test_duplicate_advisory_id_rejected(labs_copy):
    path = labs_copy / CHAINED
    text = path.read_text()
    path.write_text(text + text[text.index("[[advisories]]") :])
    with pytest.raises(LabConfigError, match=r"advisories\[1\]\.id: duplicate"):
        labs_loader.parse_lab_toml(path)


@pytest.mark.django_db
def test_bad_commit_section_leaves_database_unchanged(labs_copy):
    labs_loader.sync_labs(labs_copy)
    edit_toml(labs_copy / CHAINED, 'severity = "high"', 'severity = "urgent"')
    with pytest.raises(LabConfigError):
        labs_loader.sync_labs(labs_copy)
    assert Lab.objects.get(slug="chained-demo").advisories[0]["severity"] == "high"
