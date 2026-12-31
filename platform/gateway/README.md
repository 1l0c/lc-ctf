# ctf-gateway

nginx container that owns host ports 20000-20199 and forwards each port to one lab instance.

## How it works

- nginx listens on the whole range with one `listen 20000-20199;` directive.
- A request arriving on port `P` is proxied to `http://p<P>:8000`. `p<P>` is the Docker DNS
  alias (`CTF_ALIAS`) the spawner gives the instance's `app` service on its team network.
- `proxy_pass` uses a variable, so the name is resolved per request through Docker's embedded
  DNS (`resolver 127.0.0.11 valid=2s`). Instances, and team networks the spawner attaches to the
  gateway after it started, are found without a reload. A port that changes owner is picked up
  within 2 seconds.
- `Host` is passed through unchanged (`$http_host`, including the port), plus
  `X-Forwarded-For`, `X-Forwarded-Proto` and `X-Forwarded-Port`. WebSocket upgrades are passed.
- If the name does not resolve or the connection fails, the gateway answers
  `502` with a plain-text page: "no lab instance is running on this port". A 502 sent by the
  lab itself is passed through unchanged.
- The spawner attaches the gateway to every `ctf-team-<id>` network. To stop lab containers
  from using the gateway to reach other teams' instances, connections from the team networks'
  address pool (`10.213.0.0/16`, the spawner's default `CTF_TEAM_SUBNET_POOL`) get `403`.
  If you change that pool, change the `deny` line in `nginx.conf` as well.
- nginx runs as the unprivileged `nginx` user, works with a read-only root filesystem and a
  tmpfs at `/tmp`, and needs no capabilities.

## Tested behaviour (nginx 1.29.8, Docker 29.1.3)

| Check | Result |
|---|---|
| `listen 20000-20199` with all 200 ports published on 127.0.0.1 | Works; Docker starts 200 `docker-proxy` processes, container starts in about 2.5 s |
| `$server_port` inside a variable `proxy_pass` | Port 20005 went to `p20005:8000` |
| Alias created after nginx started, on a network attached to the running gateway | Resolved on the next request, no reload |
| `Host` header | `127.0.0.1:20005` and a custom `example.test:20005` arrived unchanged |
| Instance removed | 502 page within the 2 s DNS validity |
| Unknown port, gateway on a user-defined network | 502 immediately (NXDOMAIN) |
| Lab's own 502 | Passed through |

The integration tests in `platform/spawner/tests` exercise all of this again through the
spawner.

## Run standalone

```sh
docker build -t ctf-gateway:latest platform/gateway
docker network create ctf-gw-demo
docker run -d --name ctf-gateway --network ctf-gw-demo --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  -p 127.0.0.1:20000-20199:20000-20199 ctf-gateway:latest
curl -i http://127.0.0.1:20000/     # 502, no instance
```

Put the gateway on a user-defined network (as Compose does). On Docker's default `bridge`
network there is no embedded DNS until the first team network is attached.

## Compose service (root compose.yaml)

```yaml
  gateway:
    build: platform/gateway
    image: ctf-gateway:latest
    container_name: ctf-gateway        # the spawner attaches networks to this exact name
    restart: unless-stopped
    ports:
      - "${CTF_BIND_ADDR:-127.0.0.1}:20000-20199:20000-20199"
    networks: [default]                # team networks are attached at runtime by the spawner
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
```

If the gateway container is recreated (for example by `docker compose up -d` after an image
change) it loses its team networks; the spawner's reconcile loop re-attaches it within
`CTF_RECONCILE_INTERVAL` seconds.
