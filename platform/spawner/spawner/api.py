"""HTTP API (see "Spawner API" in docs/contracts.md)."""

import asyncio
import contextlib
import hmac
import json
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings
from .core import (Spawner, SpawnerError, parse_team_id_path, validate_flags, validate_seconds,
                   validate_team_id)
from .docker import DockerCLI

log = logging.getLogger("spawner.api")

MAX_BODY = 16 * 1024


def error(code: str, message: str, status: int | None = None) -> JSONResponse:
    status = status or SpawnerError.STATUS.get(code, 500)
    return JSONResponse({"error": code, "message": message}, status_code=status)


async def read_body(request: Request, allowed: set[str], required: set[str]) -> dict:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise SpawnerError("bad_request", "request body too large")
    try:
        body = json.loads(raw or b"null")
    except ValueError:
        raise SpawnerError("bad_request", "body must be JSON") from None
    if not isinstance(body, dict):
        raise SpawnerError("bad_request", "body must be a JSON object")
    extra = set(body) - allowed
    if extra:
        raise SpawnerError("bad_request", f"unexpected fields: {', '.join(sorted(extra))}")
    missing = required - set(body)
    if missing:
        raise SpawnerError("bad_request", f"missing fields: {', '.join(sorted(missing))}")
    return body


def create_app(settings: Settings, spawner: Spawner | None = None,
               run_reconcile: bool = True) -> FastAPI:
    spawner = spawner or Spawner(settings, DockerCLI(settings.docker_bin, settings.docker_timeout))
    token = settings.token.encode()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(spawner.reconcile_forever()) if run_reconcile else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="ctf-spawner", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.spawner = spawner

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if request.url.path != "/healthz":
            given = request.headers.get("x-spawner-token", "").encode()
            if not hmac.compare_digest(given, token):
                return error("unauthorized", "missing or invalid X-Spawner-Token")
        return await call_next(request)

    @app.exception_handler(SpawnerError)
    async def spawner_error(_: Request, exc: SpawnerError):
        return error(exc.code, exc.message, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        return error("bad_request", "invalid request")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        return error("bad_request", str(exc.detail), exc.status_code)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.exception("unhandled error")
        return error("internal", "internal error")

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/labs")
    async def labs():
        return {"labs": spawner.labs()}

    @app.get("/instances")
    async def list_instances(request: Request):
        params = dict(request.query_params)
        if set(params) - {"team_id"}:
            raise SpawnerError("bad_request", "unexpected query parameters")
        team_id = parse_team_id_path(params["team_id"]) if "team_id" in params else None
        return {"instances": await spawner.list_instances(team_id)}

    @app.post("/instances")
    async def start(request: Request):
        keys = {"lab", "team_id", "flags", "lifetime_seconds"}
        body = await read_body(request, keys, keys)
        lab = spawner.require_lab(body["lab"])
        team_id = validate_team_id(body["team_id"])
        flags = validate_flags(body["flags"])
        lifetime = validate_seconds(body["lifetime_seconds"], "lifetime_seconds",
                                    settings.max_lifetime_seconds)
        return await spawner.start(lab, team_id, flags, lifetime)

    @app.post("/instances/{lab}/{team_id}/extend")
    async def extend(lab: str, team_id: str, request: Request):
        lab = spawner.require_lab(lab)
        tid = parse_team_id_path(team_id)
        body = await read_body(request, {"seconds"}, {"seconds"})
        seconds = validate_seconds(body["seconds"], "seconds", settings.max_lifetime_seconds)
        return await spawner.extend(lab, tid, seconds)

    @app.post("/instances/{lab}/{team_id}/restart")
    async def restart(lab: str, team_id: str, request: Request):
        lab = spawner.require_lab(lab)
        tid = parse_team_id_path(team_id)
        keys = {"flags", "lifetime_seconds"}
        body = await read_body(request, keys, keys)
        flags = validate_flags(body["flags"])
        lifetime = validate_seconds(body["lifetime_seconds"], "lifetime_seconds",
                                    settings.max_lifetime_seconds)
        return await spawner.restart(lab, tid, flags, lifetime)

    @app.delete("/instances/{lab}/{team_id}")
    async def stop(lab: str, team_id: str):
        lab = spawner.require_lab(lab)
        tid = parse_team_id_path(team_id)
        await spawner.stop(lab, tid)
        return {"ok": True}

    return app
