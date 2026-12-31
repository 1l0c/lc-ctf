#!/usr/bin/env python3
"""Static Compose fallback: every team's instance of every listed lab, on fixed ports.

    python3 scripts/gen_static_compose.py --teams 3,4,7 --labs price-tag,notes
    python3 scripts/gen_static_compose.py --count 6 --labs session1
    docker compose stop spawner gateway             # the static file takes over the lab ports
    docker compose -f static-compose.json up -d --wait
    ...
    docker compose -f static-compose.json down
    docker compose up -d --wait                     # back to normal

Use it only when the spawner cannot start instances during a session. Standard library plus
the `docker compose` CLI (each lab's compose.yml is rendered with `docker compose config`,
with the same variables the spawner sets).

What it writes (default `static-compose.json`, Compose accepts JSON; mode 600 because it
contains every flag) and `static-ports.txt` (the table to hand out):

- Project `ctf-static`. Each instance's services are renamed `<lab>-t<team>-<service>`.
- Flags: derived like the backend, `FLAG{hmac_sha256(CTF_FLAG_SECRET, "<team>:<lab>:<stage>")[:32]}`,
  with `CTF_FLAG_SECRET` from `.env`, so the platform accepts them. Team ids are the ids on
  the Control page (Teams table), not the team names.
- Ports: fixed, `--base-port` (20000) + team index * number of labs + lab index, in the
  same 20000-20199 range, so at most 200 instances.
- Networks: one internal network `ctf-static-team-<id>` per team (subnet 10.213.128+i.0/24,
  inside the pool the gateway refuses requests from, with no host address), plus each lab's
  private networks (10.213.192+j.0/24, also internal with no host address). Nothing uses
  Docker's default address pool except the gateway's own `edge` network.
- A gateway `ctf-static-gateway` built from the platform's gateway image (same nginx config),
  publishing only the assigned ports on 127.0.0.1 (CTF_BIND_ADDR from .env). The platform's
  own gateway holds the same ports, so stop it (and the broken spawner) first.

Limits, honestly:

- The platform's instance panel does not know about these instances: Start, Extend, Restart
  and Stop answer that the instance service is not reachable, and the panel shows no link.
  Teams take their links from static-ports.txt (the facilitator hands them out). Flags,
  questions, fixes, hints and the leaderboard work as usual.
- Every instance runs for the whole session (no expiry, no 3-instance limit): memory is
  about 60 MB per instance, so 8 teams x 10 labs is roughly 5 GB.
- A team cannot reset its own instance. The facilitator restarts one with
  `docker compose -f static-compose.json restart <lab>-t<team>-app` (same flag, fresh data).
- Do not run it next to spawner instances of the same teams; stop those first.
"""

import argparse
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = ROOT / "labs"
PROJECT = "ctf-static"
TEAM_SUBNET = "10.213.{}.0/24"
TEAM_SUBNET_FIRST, PRIVATE_SUBNET_FIRST = 128, 192


def read_env() -> dict[str, str]:
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                env[key.strip()] = value.strip()
    return env


def derive_flag(secret: str, team_id: int, slug: str, stage: str) -> str:
    """Same as platform/backend/ctf/services/flags.py."""
    body = hmac.new(secret.encode(), f"{team_id}:{slug}:{stage}".encode(), hashlib.sha256).hexdigest()[:32]
    return "FLAG{" + body + "}"


def render(slug: str, env: dict[str, str]) -> dict:
    """The lab's compose.yml with the spawner's variables interpolated, as a dict."""
    out = subprocess.run(
        ["docker", "compose", "-p", "ctf-render", "-f", str(LABS_DIR / slug / "compose.yml"),
         "config", "--format", "json", "--no-path-resolution"],
        env={**os.environ, **env}, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise SystemExit(f"error: docker compose config failed for {slug}: {out.stderr.strip()}")
    return json.loads(out.stdout)


def escape(value):
    """Compose interpolates `$` again when it reads the generated file."""
    if isinstance(value, str):
        return value.replace("$", "$$")
    if isinstance(value, list):
        return [escape(v) for v in value]
    if isinstance(value, dict):
        return {k: escape(v) for k, v in value.items() if v is not None}
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--teams", help="comma-separated team ids (from the Control page)")
    group.add_argument("--count", type=int, help="team ids 1..N (a fresh database numbers teams from 1)")
    parser.add_argument("--labs", required=True,
                        help="comma-separated lab slugs, or `session1` / `all` (from labs/*/lab.toml)")
    parser.add_argument("--base-port", type=int, default=20000)
    parser.add_argument("--out", default=str(ROOT / "static-compose.json"))
    args = parser.parse_args()

    env_file = read_env()
    secret = env_file.get("CTF_FLAG_SECRET")
    if not secret:
        print("error: CTF_FLAG_SECRET not found in .env", file=sys.stderr)
        return 1
    bind = env_file.get("CTF_BIND_ADDR") or "127.0.0.1"
    public_host = env_file.get("CTF_PUBLIC_HOST") or bind

    team_ids = list(range(1, args.count + 1)) if args.count else [int(t) for t in args.teams.split(",") if t.strip()]
    specs = {p.parent.name: tomllib.loads(p.read_text()) for p in sorted(LABS_DIR.glob("*/lab.toml"))}
    if args.labs in ("all", "session1"):
        labs = sorted((s for s, spec in specs.items() if args.labs == "all" or spec.get("session1")),
                      key=lambda s: specs[s]["number"])
    else:
        labs = [s.strip() for s in args.labs.split(",") if s.strip()]
    unknown = [s for s in labs if s not in specs]
    if unknown or not labs or not team_ids:
        print(f"error: unknown labs {unknown}" if unknown else "error: no labs or no teams", file=sys.stderr)
        return 1
    if len(team_ids) * len(labs) > 20199 - args.base_port + 1 or len(team_ids) > 64:
        print("error: too many instances for the port range (or more than 64 teams)", file=sys.stderr)
        return 1

    services: dict = {
        "gateway": {
            "image": "ctf-gateway:latest",
            "container_name": "ctf-static-gateway",
            "read_only": True, "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"],
            "tmpfs": ["/tmp"], "mem_limit": "128m", "pids_limit": 128, "restart": "unless-stopped",
            "ports": [], "networks": ["edge"],
        },
    }
    networks: dict = {"edge": {"name": "ctf-static-edge"}}
    table = []
    private_index = 0
    for t_index, team_id in enumerate(team_ids):
        team_net = f"team-{team_id}"
        networks[team_net] = {
            "name": f"ctf-static-team-{team_id}", "internal": True,
            "driver_opts": {"com.docker.network.bridge.inhibit_ipv4": "true"},
            "ipam": {"config": [{"subnet": TEAM_SUBNET.format(TEAM_SUBNET_FIRST + t_index)}]},
        }
        services["gateway"]["networks"].append(team_net)
        for l_index, slug in enumerate(labs):
            port = args.base_port + t_index * len(labs) + l_index
            flags = {st["key"]: derive_flag(secret, team_id, slug, st["key"]) for st in specs[slug]["stages"]}
            doc = render(slug, {"CTF_FLAGS": json.dumps(flags), "CTF_TEAM_ID": str(team_id),
                                "CTF_NETWORK": f"ctf-static-team-{team_id}", "CTF_ALIAS": f"p{port}",
                                "CTF_PUBLIC_PORT": str(port)})
            prefix = f"{slug}-t{team_id}"
            net_map = {}
            for name, net in doc.get("networks", {}).items():
                if net.get("external"):
                    net_map[name] = team_net  # the team network (`team` in every lab)
                    continue
                if PRIVATE_SUBNET_FIRST + private_index > 255:
                    print("error: too many private lab networks", file=sys.stderr)
                    return 1
                new = f"{prefix}-{name}"
                networks[new] = {**{k: v for k, v in net.items() if k not in ("name", "ipam")},
                                 "name": f"ctf-static-{new}",
                                 "ipam": {"config": [{"subnet": TEAM_SUBNET.format(PRIVATE_SUBNET_FIRST + private_index)}]}}
                private_index += 1
                net_map[name] = new
            for name, svc in doc["services"].items():
                svc = {k: v for k, v in svc.items() if k not in ("build", "container_name")}
                svc["networks"] = {net_map[n]: cfg for n, cfg in (svc.get("networks") or {}).items()}
                if "depends_on" in svc:
                    svc["depends_on"] = {f"{prefix}-{d}": cfg for d, cfg in svc["depends_on"].items()}
                svc["pull_policy"] = "never"
                services[f"{prefix}-{name}"] = escape(svc)
            services["gateway"]["ports"].append(f"{bind}:{port}:{port}")
            table.append((team_id, slug, port, f"http://{public_host}:{port}"))

    compose = {"name": PROJECT, "services": services, "networks": networks}
    out = Path(args.out)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(compose, handle, indent=2)
    os.chmod(out, 0o600)
    ports = out.with_name("static-ports.txt")
    lines = [f"{'team':>5}  {'lab':<14} url"] + [f"{t:>5}  {s:<14} {u}" for t, s, _, u in table]
    ports.write_text("\n".join(lines) + "\n")
    print(f"Wrote {out} ({len(table)} instances of {len(labs)} lab(s) for {len(team_ids)} team(s); contains flags, mode 600)")
    print(f"Wrote {ports}:\n")
    print("\n".join(lines))
    print("\nNext:\n  docker compose stop spawner gateway\n"
          f"  docker compose -f {out} up -d --wait\n"
          f"Afterwards:\n  docker compose -f {out} down && docker compose up -d --wait")
    return 0


if __name__ == "__main__":
    sys.exit(main())
