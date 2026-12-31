"""Shared helpers for lab tests. Standard library only (Python 3.11+ for tomllib).

A lab test (labs/<slug>/tests/test_lab.py) imports this module and:

  1. validates lab.toml against the contract (validate_lab_toml),
  2. builds the image and checks no lab metadata is inside it (LabInstance.build, image_files),
  3. starts the lab exactly like the spawner (LabInstance.up),
  4. talks to it from a throwaway helper container on the team network (run_helper),
  5. checks the flag is not in the server environment or on disk (server_environ_leaks,
     files_containing),
  6. runs solve.py and compares the flag (solve),
  7. applies each fix diff to a copy of the source and runs a check script against it
     inside the lab image (patched_copy, run_in_image),
  8. tears everything down (down), also on failure.

Every Docker object created here is prefixed with `ctf-`.
"""
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LAB_UID = "10001:10001"

# ---------------------------------------------------------------------------- reporting


class Checker:
    def __init__(self):
        self.failures = []
        self.passes = 0

    def check(self, condition, label, detail=""):
        if condition:
            self.passes += 1
            print(f"  PASS  {label}")
        else:
            self.failures.append(label)
            print(f"  FAIL  {label}" + (f"\n        {detail}" if detail else ""))
        return condition

    def section(self, title):
        print(f"\n== {title}")

    def summary(self):
        print(f"\n{self.passes} passed, {len(self.failures)} failed")
        for label in self.failures:
            print(f"  failed: {label}")
        return 1 if self.failures else 0


def run(cmd, *, env=None, check=True, timeout=600, input=None):
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout,
                            input=input)
    if check and result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}\n"
                           f"{result.stdout}\n{result.stderr}")
    return result


def random_flag():
    return "FLAG{" + secrets.token_hex(16) + "}"


# ---------------------------------------------------------------------------- lab.toml

ANSWER_TYPES = {"identifier", "number", "path", "regex", "text"}
DIFFICULTIES = {"easy", "medium", "hard", "insane"}


def load_lab_toml(lab_dir):
    with open(Path(lab_dir) / "lab.toml", "rb") as fh:
        return tomllib.load(fh)


def validate_lab_toml(lab_dir, checker):
    """Structural checks from docs/contracts.md. Returns the parsed file."""
    lab_dir = Path(lab_dir)
    lab = load_lab_toml(lab_dir)
    c = checker.check
    for key in ("slug", "number", "title", "category", "tag", "difficulty", "format",
                "session1", "lifetime_minutes", "description", "source", "solution", "stages"):  # takeaway is optional
        c(key in lab, f"lab.toml has `{key}`")
    c(lab.get("slug") == lab_dir.name, "slug matches the folder name")
    c(re.fullmatch(r"[a-z0-9-]+", lab.get("slug", "")) is not None, "slug is [a-z0-9-]")
    c(lab.get("difficulty") in DIFFICULTIES, "difficulty is a known value")
    c(lab.get("format") in {"guided", "chained"}, "format is guided or chained")
    for path in lab.get("source", []):
        c((lab_dir / path).is_file(), f"source file exists: {path}")
    stages = lab.get("stages", [])
    if lab.get("format") == "guided":
        c(len(stages) == 1 and stages[0].get("key") == "main", "guided lab has one stage `main`")
        c(lab.get("lifetime_minutes") == 15, "guided lab lifetime is 15 minutes")
    for stage in stages:
        key = stage.get("key", "")
        c(re.fullmatch(r"[a-z0-9_]+", key) is not None, f"stage key `{key}` is [a-z0-9_]")
        c(bool(stage.get("hint")), f"stage `{key}` has a hint")
        questions = stage.get("questions", [])
        if lab.get("format") == "guided":
            c(1 <= len(questions) <= 4, f"stage `{key}` has 1 to 4 questions")
        for q in questions:
            c(q.get("answer_type") in ANSWER_TYPES and q.get("answers") and q.get("format_hint")
              and q.get("prompt"), f"question is complete: {q.get('prompt')!r}")
        for fix in stage.get("fixes", []):
            options = fix.get("options", [])
            c(len(options) == 4, "fix has exactly four options")
            c(sum(1 for o in options if o.get("correct") is True) == 1,
              "fix has exactly one correct option")
            c(all(o.get("why") and o.get("diff") for o in options), "every option has diff and why")
            c(bool(fix.get("explanation")), "fix has an explanation")
            for i, option in enumerate(options):
                ok, out = diff_applies(lab_dir, option["diff"])
                c(ok, f"fix option {i + 1} diff applies cleanly to the source", out)

    # Optional sections for the commit and advisory viewers (same rules as the backend loader).
    import datetime as dt

    def utc_datetime(value):
        if isinstance(value, str):
            try:
                value = dt.datetime.fromisoformat(value.strip())
            except ValueError:
                return False
        return (isinstance(value, dt.datetime) and value.tzinfo is not None
                and value.utcoffset() == dt.timedelta(0))

    def iso_date(value):
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
            try:
                value = dt.date.fromisoformat(value.strip())
            except ValueError:
                return False
        return isinstance(value, dt.date) and not isinstance(value, dt.datetime)

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    commits = lab.get("commits", [])
    if "commits" in lab:
        c(isinstance(commits, list) and all(isinstance(x, dict) for x in commits),
          "commits is an array of tables ([[commits]])")
    hashes = set()
    for i, commit in enumerate(commits if isinstance(commits, list) else []):
        if not isinstance(commit, dict):
            continue
        label = f"commit {i + 1} ({commit.get('hash')!r})"
        c(set(commit) == {"hash", "author", "date", "message", "diff"},
          f"{label} has exactly hash, author, date, message, diff", str(sorted(commit)))
        h = commit.get("hash")
        c(isinstance(h, str) and re.fullmatch(r"[0-9a-fA-F]{7,40}", h) is not None,
          f"{label} hash is 7 to 40 hex characters")
        c(str(h).lower() not in hashes, f"{label} hash is unique")
        hashes.add(str(h).lower())
        c(all(text(commit.get(k)) for k in ("author", "message", "diff")),
          f"{label} author, message and diff are non-empty text")
        c(utc_datetime(commit.get("date")), f"{label} date is ISO-8601 UTC")

    advisories = lab.get("advisories", [])
    if "advisories" in lab:
        c(isinstance(advisories, list) and all(isinstance(x, dict) for x in advisories),
          "advisories is an array of tables ([[advisories]])")
    ids = set()
    for i, advisory in enumerate(advisories if isinstance(advisories, list) else []):
        if not isinstance(advisory, dict):
            continue
        label = f"advisory {i + 1} ({advisory.get('id')!r})"
        c(set(advisory) == {"id", "package", "severity", "affected", "fixed", "title",
                            "published", "body"},
          f"{label} has exactly id, package, severity, affected, fixed, title, published, body",
          str(sorted(advisory)))
        c(all(text(advisory.get(k)) for k in ("id", "package", "affected", "fixed", "title", "body")),
          f"{label} text fields are non-empty")
        c(advisory.get("id") not in ids, f"{label} id is unique")
        ids.add(advisory.get("id"))
        c(advisory.get("severity") in {"low", "medium", "high", "critical"},
          f"{label} severity is low, medium, high or critical")
        c(iso_date(advisory.get("published")), f"{label} published is an ISO date")
    return lab


def normalise(answer, answer_type):
    """Approximation of the backend's normalisation (labs.md, "Answer checking")."""
    a = " ".join(answer.strip().split()).strip("\"'`").rstrip(".").lower()
    if answer_type == "identifier":
        a = a.removesuffix("()").rsplit(".", 1)[-1]
    elif answer_type == "path":
        a = re.sub(r"^[a-z]+://[^/]+", "", a).strip("/")
    elif answer_type == "number":
        a = str(float(a)).removesuffix(".0")
    return a


def check_answers(stage, observed, checker):
    """`observed` maps question index -> the true value measured on the running lab."""
    for i, q in enumerate(stage.get("questions", [])):
        truth = observed.get(i)
        if truth is None:
            checker.check(False, f"question {i + 1} has an observed value to compare with")
            continue
        for answer in q["answers"]:
            if q["answer_type"] == "regex":
                ok = re.fullmatch(answer, str(truth), re.IGNORECASE) is not None
            else:
                ok = normalise(answer, q["answer_type"]) == normalise(str(truth), q["answer_type"])
            checker.check(ok, f"Q{i + 1} accepted answer {answer!r} is true (observed {truth!r})")


# ---------------------------------------------------------------------------- diffs


def diff_applies(src_dir, diff):
    work = Path(tempfile.mkdtemp(prefix="ctf-diffcheck-"))
    try:
        shutil.copytree(src_dir, work / "src", ignore=_ignore)
        r = run(["patch", "-p1", "--dry-run", "--batch", "-d", str(work / "src")],
                input=diff, check=False)
        return r.returncode == 0, r.stdout + r.stderr
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ignore(directory, names):
    return {n for n in names if n in {"__pycache__", "tests", ".venv"} or n.endswith(".pyc")}


def patched_copy(src_dir, diff=None):
    """Copy the lab source to a temp dir (readable by the container user) and apply `diff`."""
    work = Path(tempfile.mkdtemp(prefix="ctf-fix-"))
    work.chmod(0o755)
    dest = work / "app"
    shutil.copytree(src_dir, dest, ignore=_ignore)
    if diff:
        run(["patch", "-p1", "--batch", "--no-backup-if-mismatch", "-d", str(dest)], input=diff)
    return dest


def run_in_image(image, app_dir, script, *, env, name):
    """Run `script` (a host path) with `app_dir` mounted as /app, no network, read-only."""
    script = Path(script).resolve()
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--read-only",
           "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
           "--user", LAB_UID, "-w", "/app",
           "-v", f"{app_dir}:/app:ro", "-v", f"{script.parent}:/check:ro",
           "--entrypoint", "python"]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += [image, f"/check/{script.name}"]
    return run(cmd, timeout=180)


# ---------------------------------------------------------------------------- instance


class LabInstance:
    """One lab instance started the way the spawner starts it."""

    def __init__(self, lab_dir, *, team_id=9001, port=20017, flags=None):
        self.lab_dir = Path(lab_dir).resolve()
        self.slug = self.lab_dir.name
        self.team_id = team_id
        self.port = port
        self.flags = flags or {"main": random_flag()}
        self.network = f"ctf-team-{team_id}"
        self.alias = f"p{port}"
        self.project = f"ctf-{self.slug}-t{team_id}"
        self.image = f"ctf-lab-{self.slug}:latest"
        self.url = f"http://{self.alias}:8000"
        self.compose = ["docker", "compose", "-p", self.project, "-f",
                        str(self.lab_dir / "compose.yml")]

    def env(self):
        import os
        env = dict(os.environ)
        env.update({
            "CTF_FLAGS": json.dumps(self.flags),
            "CTF_TEAM_ID": str(self.team_id),
            "CTF_NETWORK": self.network,
            "CTF_ALIAS": self.alias,
            "CTF_PUBLIC_PORT": str(self.port),
        })
        return env

    # -- lifecycle

    def build(self):
        run(["docker", "compose", "-f", str(self.lab_dir / "compose.yml"), "build", "-q"],
            env=self.env())

    def up(self):
        """Create the team network and start the lab. Returns seconds until healthy."""
        if run(["docker", "network", "inspect", self.network], check=False).returncode != 0:
            run(["docker", "network", "create", "--internal",
                 "-o", "com.docker.network.bridge.inhibit_ipv4=true", self.network])
        start = time.monotonic()
        run(self.compose + ["up", "-d", "--no-build", "--pull", "never", "--wait"], env=self.env(), timeout=180)
        return time.monotonic() - start

    def down(self):
        run(self.compose + ["down", "-v", "--remove-orphans"], env=self.env(), check=False)
        run(["docker", "network", "rm", self.network], check=False)

    def container(self, service="app"):
        return run(self.compose + ["ps", "-q", service], env=self.env()).stdout.strip()

    # -- access

    def exec(self, *cmd, env=None):
        args = ["docker", "exec", "-w", "/app"]
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        return run(args + [self.container()] + list(cmd), check=False)

    def django(self, code):
        """Run Python with Django set up inside the app container (for answer checks)."""
        prelude = ("import os, django; os.environ.setdefault('DJANGO_SETTINGS_MODULE',"
                   " 'config.settings'); django.setup()\n")
        return self.exec("python", "-c", prelude + code, env={"DJANGO_SECRET_KEY": "test"})

    def run_helper(self, script, *args):
        """Run a host Python script in a throwaway container on the team network."""
        script = Path(script).resolve()
        cmd = ["docker", "run", "--rm", "--name", f"{self.project}-helper",
               "--network", self.network, "--read-only", "--cap-drop", "ALL",
               "--user", LAB_UID, "-v", f"{script.parent}:/check:ro",
               "--entrypoint", "python", self.image, f"/check/{script.name}", *args]
        return run(cmd, check=False, timeout=180)

    def solve(self):
        r = self.run_helper(self.lab_dir / "solve.py", self.url)
        try:
            return r.returncode, json.loads(r.stdout.strip().splitlines()[-1]), r
        except (ValueError, IndexError):
            return r.returncode, None, r

    # -- leak checks

    _ENV_SCAN = r"""
import json, os, sys
needle = sys.argv[1].encode()
me = str(os.getpid())
found = []
for pid in os.listdir('/proc'):
    if not pid.isdigit() or pid == me:
        continue
    try:
        cmdline = open(f'/proc/{pid}/cmdline', 'rb').read()
        environ = open(f'/proc/{pid}/environ', 'rb').read()
    except OSError:
        continue
    if b'gunicorn' not in cmdline:
        continue
    found.append({'pid': int(pid), 'leaks': b'CTF_FLAGS' in environ or needle in environ})
print(json.dumps(found))
"""

    def server_environ_leaks(self):
        """[{pid, leaks}] for every Gunicorn process (master and workers)."""
        needle = next(iter(self.flags.values()))
        r = self.exec("python", "-c", self._ENV_SCAN, needle)
        return json.loads(r.stdout)

    def files_containing(self, needle, exclude=("proc", "sys", "dev", "tmp")):
        """Files on the container's disk (outside /tmp) that contain `needle`."""
        args = ["grep", "-rlsF"] + [f"--exclude-dir={d}" for d in exclude] + [needle, "/"]
        return [line for line in self.exec(*args).stdout.splitlines() if line]

    # -- measurements

    def image_files(self):
        r = run(["docker", "run", "--rm", "--name", f"{self.project}-ls", "--network", "none",
                 "--entrypoint", "sh", self.image, "-c",
                 "find /app -not -path '*/__pycache__*' | sed 's#^/app/##'"])
        return set(r.stdout.split())

    def image_size_mb(self):
        size = run(["docker", "image", "inspect", "-f", "{{.Size}}", self.image]).stdout
        return int(size) / 1_000_000

    def memory_usage(self):
        return run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}",
                    self.container()]).stdout.strip()


def list_ctf_resources(prefix):
    """Containers and networks whose name starts with `prefix` (for the teardown proof)."""
    containers = run(["docker", "ps", "-a", "--filter", f"name=^{prefix}",
                      "--format", "{{.Names}}"]).stdout.split()
    networks = run(["docker", "network", "ls", "--filter", f"name=^{prefix}",
                    "--format", "{{.Name}}"]).stdout.split()
    return containers + networks
