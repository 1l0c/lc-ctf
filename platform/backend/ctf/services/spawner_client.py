"""HTTP client for the spawner service (docs/contracts.md, "Spawner API").

The spawner is the source of truth for instances. Every call has a short timeout; any failure
(network, timeout, HTTP error, malformed JSON) is raised as ``SpawnerError`` with a machine code
and a message that is safe to show to participants. Details are logged, never returned.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote

import httpx
from django.conf import settings

logger = logging.getLogger("ctf.spawner")

TOKEN_HEADER = "X-Spawner-Token"
STATES = ("starting", "running")

# User-safe messages per spawner error code; the spawner's own message is only logged.
SAFE_MESSAGES = {
    "unknown_lab": "This lab cannot be started on the instance host.",
    "no_free_port": "No free port is available right now; try again in a minute.",
    "start_failed": "The instance failed to start; try again.",
    "not_running": "No instance is running for this lab.",
    "bad_request": "The instance service rejected the request.",
    "unauthorized": "The instance service is misconfigured; tell the facilitator.",
    "internal": "The instance service had an internal error; try again.",
    "unavailable": "The instance service is not reachable; try again shortly.",
    "bad_response": "The instance service returned an unexpected answer; try again.",
}


class SpawnerError(Exception):
    """A spawner call failed. ``code`` is the spawner's error code (or unavailable / bad_response)."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code if code in SAFE_MESSAGES else "bad_response"
        self.detail = detail
        super().__init__(f"spawner error {self.code}: {detail}")

    @property
    def user_message(self) -> str:
        """A message that is safe to show to participants."""
        return SAFE_MESSAGES[self.code]


@dataclass(frozen=True)
class SpawnedInstance:
    """A running (or starting) instance as reported by the spawner.

    ``remaining_seconds`` is the spawner's own count, so clock skew between containers does not matter.
    """

    lab: str
    team_id: int
    state: str
    port: int
    expires_at: datetime
    remaining_seconds: int


def parse_instance(data: object) -> SpawnedInstance:
    """Validate one ``Instance`` object from the spawner. Raises ``SpawnerError(bad_response)``."""
    try:
        if not isinstance(data, dict):
            raise TypeError("not an object")
        lab, team_id, state, port = data["lab"], data["team_id"], data["state"], data["port"]
        if not isinstance(lab, str) or not lab or len(lab) > 64:
            raise ValueError("lab")
        if isinstance(team_id, bool) or not isinstance(team_id, int):
            raise ValueError("team_id")
        if state not in STATES:
            raise ValueError("state")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port")
        expires_at = datetime.fromisoformat(str(data["expires_at"]))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        remaining = data.get("remaining_seconds")
        if isinstance(remaining, bool) or not isinstance(remaining, int):
            remaining = 0
    except (KeyError, TypeError, ValueError) as exc:
        raise SpawnerError("bad_response", f"invalid instance {data!r}: {exc}") from exc
    return SpawnedInstance(lab, team_id, state, port, expires_at, max(0, remaining))


class SpawnerClient:
    """Calls the spawner API. ``transport`` lets tests plug in a mocked HTTP layer."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float | None = None,
        start_timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url if base_url is not None else settings.CTF_SPAWNER_URL).rstrip("/")
        self.token = token if token is not None else settings.CTF_SPAWNER_TOKEN
        self.timeout = timeout if timeout is not None else settings.CTF_SPAWNER_TIMEOUT
        self.start_timeout = start_timeout if start_timeout is not None else settings.CTF_SPAWNER_START_TIMEOUT
        self.transport = transport

    # ---- low level ----

    def _request(self, method: str, path: str, *, json: dict | None = None, params=None, slow: bool = False):
        read = self.start_timeout if slow else self.timeout
        timeout = httpx.Timeout(read, connect=min(3.0, read))
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=timeout, transport=self.transport, follow_redirects=False) as client:
                response = client.request(method, url, json=json, params=params, headers={TOKEN_HEADER: self.token})
        except httpx.HTTPError as exc:
            logger.warning("Spawner %s %s failed: %s", method, path, exc.__class__.__name__)
            raise SpawnerError("unavailable", f"{exc.__class__.__name__}: {exc}") from exc
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code >= 400:
            code = body.get("error") if isinstance(body, dict) else None
            message = body.get("message") if isinstance(body, dict) else response.text[:200]
            logger.warning("Spawner %s %s -> %s %s: %s", method, path, response.status_code, code, message)
            raise SpawnerError(code if isinstance(code, str) else "bad_response", f"HTTP {response.status_code}")
        if not isinstance(body, dict):
            logger.warning("Spawner %s %s returned a non-object body", method, path)
            raise SpawnerError("bad_response", "body is not a JSON object")
        return body

    @staticmethod
    def _path(lab: str, team_id: int) -> str:
        return f"/instances/{quote(lab, safe='')}/{int(team_id)}"

    # ---- API ----

    def healthy(self) -> bool:
        """True when ``GET /healthz`` answers ``{"ok": true}``."""
        try:
            return self._request("GET", "/healthz").get("ok") is True
        except SpawnerError:
            return False

    def list_instances(self, team_id: int | None = None) -> list[SpawnedInstance]:
        """Running instances of one team, or of every team when ``team_id`` is None."""
        params = {"team_id": int(team_id)} if team_id is not None else None
        body = self._request("GET", "/instances", params=params)
        items = body.get("instances")
        if not isinstance(items, list):
            raise SpawnerError("bad_response", "instances is not a list")
        result = []
        for item in items:
            try:
                instance = parse_instance(item)
            except SpawnerError as exc:
                logger.warning("Ignoring a malformed instance from the spawner: %s", exc.detail)
                continue
            if team_id is None or instance.team_id == int(team_id):
                result.append(instance)
        return result

    def start(self, lab: str, team_id: int, flags: dict[str, str], lifetime_seconds: int) -> SpawnedInstance:
        """Start an instance (idempotent on the spawner side)."""
        payload = {"lab": lab, "team_id": int(team_id), "flags": flags, "lifetime_seconds": int(lifetime_seconds)}
        return parse_instance(self._request("POST", "/instances", json=payload, slow=True))

    def extend(self, lab: str, team_id: int, seconds: int) -> SpawnedInstance:
        """Add ``seconds`` to a running instance's lifetime."""
        body = self._request("POST", f"{self._path(lab, team_id)}/extend", json={"seconds": int(seconds)})
        return parse_instance(body)

    def restart(self, lab: str, team_id: int, flags: dict[str, str], lifetime_seconds: int) -> SpawnedInstance:
        """Replace an instance with fresh containers (the port may change)."""
        payload = {"flags": flags, "lifetime_seconds": int(lifetime_seconds)}
        return parse_instance(self._request("POST", f"{self._path(lab, team_id)}/restart", json=payload, slow=True))

    def stop(self, lab: str, team_id: int) -> None:
        """Stop an instance; succeeds when nothing was running."""
        self._request("DELETE", self._path(lab, team_id), slow=True)


def get_client() -> SpawnerClient:
    """Return a client configured from the settings (patched in tests)."""
    return SpawnerClient()
