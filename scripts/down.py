#!/usr/bin/env python3
"""Stop the CTF platform safely (standard library only).

    python3 scripts/down.py                stop lab instances, then the platform; keep the data
    python3 scripts/down.py --delete-data  also delete the data volume (teams, scores, settings)

A plain `docker compose down` would leave running lab instances behind, so this first runs
the spawner's clean-up (`docker compose exec spawner python -m spawner cleanup`). If the
spawner is not running, it is started on its own for the clean-up.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "--project-directory", str(ROOT), "-f", str(ROOT / "compose.yaml")]


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print("+ " + " ".join(cmd[len(COMPOSE):] if cmd[: len(COMPOSE)] == COMPOSE else cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=check)


def spawner_running() -> bool:
    out = subprocess.run(COMPOSE + ["ps", "--format", "json", "spawner"], cwd=ROOT,
                         capture_output=True, text=True, check=False).stdout
    for line in out.splitlines():
        try:
            if json.loads(line).get("State") == "running":
                return True
        except json.JSONDecodeError:
            continue
    return False


def leftovers() -> list[str]:
    """Lab instance containers and team networks still present."""
    rows = subprocess.run(["docker", "ps", "-a", "--filter", "label=com.docker.compose.project",
                           "--format", '{{.Names}}\t{{.Label "com.docker.compose.project"}}'],
                          capture_output=True, text=True, check=False).stdout.splitlines()
    nets = subprocess.run(["docker", "network", "ls", "--format", "{{.Name}}", "--filter", "name=ctf-team-"],
                          capture_output=True, text=True, check=False).stdout.split()
    instances = []
    for row in rows:
        name, _, project = row.partition("\t")
        if project.startswith("ctf-") or project == "ctf":
            instances.append(name)
    return instances + [n for n in nets if n.startswith("ctf-team-")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--delete-data", action="store_true",
                        help="also delete the backend data volume (teams, scores, event state)")
    args = parser.parse_args()

    if not spawner_running():
        print("spawner is not running; starting it for the clean-up")
        run(COMPOSE + ["up", "-d", "--wait", "spawner"], check=False)
    cleanup = run(COMPOSE + ["exec", "-T", "spawner", "python", "-m", "spawner", "cleanup"], check=False)
    if cleanup.returncode != 0:
        print("error: the spawner clean-up failed; the platform was left running so you can retry.\n"
              "Check `docker compose logs spawner`, or remove instances by hand.", file=sys.stderr)
        return 1

    down = COMPOSE + ["down", "--remove-orphans"]
    if args.delete_data:
        down.append("--volumes")
    if run(down, check=False).returncode != 0:
        return 1

    rest = leftovers()
    if rest:
        print("warning: still present: " + " ".join(rest), file=sys.stderr)
        return 1
    print("Stopped." + (" Data volume deleted." if args.delete_data else " Data kept (volume ctf-backend-data)."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
