"""The web app: a JSON API, a live Server-Sent Events stream, and the static single-page UI."""

import asyncio
import signal
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles

from . import __version__, auth, config
from .actions import ActionError, can_act, check_same_origin, identity
from .alerts import merge_rules, validate_rules
from .docker_api import NAME_RE, DockerError
from .engine import Engine
from .history import HOST_KEYS, RANGES

STATIC = Path(__file__).parent / "static"
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
}


def viewers(s: config.Settings) -> tuple[str, ...]:
    """Who may open the page: everyone in ALLOWED_LOGINS plus the view-only VIEW_LOGINS."""
    return tuple(dict.fromkeys(s.allowed_logins + config._list("VIEW_LOGINS")))


def create_app(settings: config.Settings | None = None, engine: Engine | None = None) -> FastAPI:
    s = settings or config.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if engine is None:
            app.state.engine = Engine(s)
            app.state.engine.start()
        yield
        if engine is None:
            await app.state.engine.stop()

    app = FastAPI(
        title="pi-dash",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    if engine is not None:  # tests pass a ready engine; the server makes its own in lifespan
        app.state.engine = engine
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    allowed_viewers = viewers(s)

    # Password login for devices without Tailscale: only when asked for, and only with a valid hash.
    public = s.public_login and s.require_tailscale
    sessions = limiter = None
    if public:
        if not auth.is_valid_hash(s.password_hash):
            raise SystemExit(
                "PUBLIC_LOGIN=1 needs DASH_PASSWORD_HASH in .env. Make it with:\n"
                "  docker compose run --rm --no-deps pi-dash python -m pidash.passwd"
            )
        sessions = auth.Sessions(s.data_dir, s.password_hash)
        limiter = auth.LoginLimiter()
        login_lock = asyncio.Lock()  # one password check at a time keeps memory use small

    def via(headers, cookies) -> tuple[str, str, str]:
        """(login, name, how): Tailscale identity first, then a password session, else nobody."""
        login, name = identity(headers)
        if login:
            return login, name, "tailscale"
        if public and sessions.valid(cookies.get(auth.COOKIE)):
            return "password login", "Password login", "password"
        return "", "", ""

    def client_key(request: Request) -> str:
        # Tailscale's proxy adds the visitor's address last; anything before it could be forged.
        fwd = request.headers.get("x-forwarded-for", "")
        return fwd.split(",")[-1].strip() or "unknown"

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        early = None
        if path != "/api/healthz" and s.require_tailscale:
            login, name, how = via(request.headers, request.cookies)
            if how == "tailscale":
                if allowed_viewers and login not in allowed_viewers:
                    early = PlainTextResponse(
                        "Your Tailscale account is not allowed to view this page.", status_code=403
                    )
            elif how == "password":
                pass
            elif not public:
                early = PlainTextResponse(
                    "Open this page through Tailscale (tailscale serve).", status_code=403
                )
            elif path == "/":
                early = FileResponse(STATIC / "login.html", headers={"Cache-Control": "no-store"})
            elif path != "/api/login" and not path.startswith("/static/"):
                early = JSONResponse({"error": "Sign in first"}, status_code=401)
        response = early or await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=604800, immutable"
        else:
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    def eng(request: Request) -> Engine:
        return request.app.state.engine

    def allowed_to_act(request: Request) -> bool:
        if not s.require_tailscale:
            return True
        login, _, how = via(request.headers, request.cookies)
        if how == "password":
            return s.public_can_act
        return can_act(login, s.allowed_logins)

    def actor(request: Request) -> str:
        if not allowed_to_act(request):
            raise ActionError(
                403,
                "This login can look but not change anything "
                "(ALLOWED_LOGINS for Tailscale, PUBLIC_CAN_ACT for the password login)",
            )
        check_same_origin(request.headers)
        login, _, _ = via(request.headers, request.cookies)
        return login or "local"

    @app.exception_handler(ActionError)
    async def action_error(_: Request, e: ActionError):
        return JSONResponse({"error": e.message}, status_code=e.status)

    # ---------------------------------------------------------------- pages
    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/healthz")
    async def healthz(request: Request):
        e = eng(request)
        fresh = e.latest is not None and time.time() * 1000 - e.latest["ts"] < 30_000
        return JSONResponse({"ok": fresh}, status_code=200 if fresh else 503)

    @app.post("/api/login")
    async def login_route(request: Request):
        if not public:
            raise ActionError(404, "Not found")
        check_same_origin(request.headers)
        who = client_key(request)
        wait = limiter.wait(who)
        if wait:
            return JSONResponse(
                {"error": f"Too many wrong tries. Try again in {wait // 60 + 1} min."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
        try:
            body = await request.json()
        except ValueError:
            body = None
        pw = body.get("password") if isinstance(body, dict) else None
        if not isinstance(pw, str) or not pw or len(pw) > 256:
            raise ActionError(400, "Enter the password")
        async with login_lock:
            ok = await asyncio.to_thread(auth.verify_password, pw, s.password_hash)
        if not ok:
            limiter.failed(who)
            print(f"pi-dash: wrong dashboard password from {who}", flush=True)
            await asyncio.sleep(auth.FAIL_DELAY_S)
            raise ActionError(401, "Wrong password")
        limiter.succeeded(who)
        resp = JSONResponse({"ok": True})
        resp.set_cookie(
            auth.COOKIE,
            sessions.issue(),
            max_age=auth.SESSION_TTL_S,
            httponly=True,
            secure=True,
            samesite="strict",
            path="/",
        )
        return resp

    @app.post("/api/logout")
    async def logout_route(request: Request):
        check_same_origin(request.headers)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(auth.COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return resp

    @app.get("/api/me")
    async def me(request: Request):
        login, name, how = via(request.headers, request.cookies)
        allowed = allowed_to_act(request)
        power = eng(request).power()
        return {
            "login": login,
            "name": name,
            "via": how,
            "can_act": allowed,
            "demo": s.demo,
            "actions": {
                "reboot": power["reboot"] and allowed,
                "restart": s.allow_restart and allowed,
            },
            "telegram": bool(s.telegram_token and s.telegram_chat_id),
            "version": __version__,
        }

    # ---------------------------------------------------------------- live data
    @app.get("/api/snapshot")
    async def snapshot(request: Request):
        e = eng(request)
        e.polled()
        return Response(e.snapshot_json(), media_type="application/json")

    @app.get("/api/stream")
    async def stream(request: Request):
        e = eng(request)

        async def gen():
            last = -1
            e.viewer_joined()
            try:
                yield "retry: 3000\n\n"
                while not await request.is_disconnected():
                    tick = await e.wait_tick(last, 15)
                    if tick == last:
                        yield ": keepalive\n\n"
                        continue
                    last = tick
                    yield f"event: snap\ndata: {e.snapshot_json()}\n\n"
            finally:
                e.viewer_left()  # nobody watching: the engine slows down

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/history")
    async def history(request: Request, key: str = "cpu", range: str = "30m"):  # noqa: A002
        if key not in HOST_KEYS or range not in RANGES:
            raise HTTPException(400, "bad key or range")
        return {"key": key, "range": range, "points": eng(request).history.host_series(key, range)}

    @app.get("/api/processes")
    async def processes(request: Request):
        return {"procs": eng(request).procs}

    # ---------------------------------------------------------------- containers
    @app.get("/api/containers/{name}")
    async def container(request: Request, name: str, range: str = "30m"):  # noqa: A002
        if not NAME_RE.match(name) or range not in RANGES:
            raise HTTPException(400, "bad name or range")
        e = eng(request)
        try:
            detail = await e.docker.inspect(name)
        except DockerError as err:
            raise HTTPException(502, str(err)) from None
        live = next((c for c in e.containers if c["name"] == name), None)
        return {"detail": detail, "live": live, "series": e.history.container_series(name, range)}

    @app.get("/api/containers/{name}/logs")
    async def container_logs(request: Request, name: str, tail: int = 200, since: int = 0):
        if not NAME_RE.match(name):
            raise HTTPException(400, "bad name")
        try:
            return {"lines": await eng(request).docker.logs(name, tail=tail, since=since)}
        except DockerError as err:
            raise HTTPException(502, str(err)) from None

    # ---------------------------------------------------------------- services and alerts
    @app.get("/api/services")
    async def services(request: Request):
        e = eng(request)
        out = []
        for sv in e.service_list():
            live = list(e.history.checks_live.get(sv["name"], []))
            out.append(
                {**sv, "history": [{"ts": r["ts"], "ok": r["ok"], "ms": r["ms"]} for r in live]}
            )
        return {"services": out}

    @app.get("/api/alerts")
    async def alerts(request: Request):
        e = eng(request)
        return {
            "active": list(e.alerts.active.values()),
            "events": e.history.events(100),
            "rules": e.alerts.rules,
            "notify": e.notify,
        }

    @app.put("/api/settings/alerts")
    async def put_alerts(request: Request):
        actor(request)
        body = await request.json()
        try:
            clean = validate_rules(body.get("rules", {}))
        except ValueError as err:
            raise ActionError(400, str(err)) from None
        e = eng(request)
        saved = e.history.get_setting("alerts", {})
        for k, v in clean.items():
            saved.setdefault(k, {}).update(v)
        e.history.set_setting("alerts", saved)
        e.set_rules(merge_rules(saved))
        if "telegram" in body.get("notify", {}):
            if not isinstance(body["notify"]["telegram"], bool):
                raise ActionError(400, "telegram must be true or false")
            e.notify = {"telegram": body["notify"]["telegram"]}
            e.history.set_setting("notify", e.notify)
        return {"rules": e.alerts.rules, "notify": e.notify}

    # ---------------------------------------------------------------- actions
    @app.post("/api/actions")
    async def create_action(request: Request):
        login = actor(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise ActionError(400, "Bad request")
        e = eng(request)
        action, target = str(body.get("action", "")), str(body.get("target", ""))
        if action == "restart" and not any(c["name"] == target for c in e.containers):
            raise ActionError(404, "No such container")
        conf = e.host_conf.get()  # fail fast with a clear message; the helper checks again anyway
        if conf is not None and action == "restart" and target not in conf["restartable"]:
            raise ActionError(403, f"{target} is not on the restart list (actions.conf)")
        if conf is not None and action == "reboot" and not conf["reboot"]:
            raise ActionError(403, "Reboot is switched off in actions.conf")
        rid = e.actions.request(action, target, login, str(body.get("confirm", "")), s)
        e.history.add_event(
            int(time.time() * 1000),
            "action",
            action,
            f"{action} {target} requested by {login}".strip(),
        )
        return {"id": rid, "status": "pending"}

    @app.get("/api/actions/{rid}")
    async def action_result(request: Request, rid: str):
        return eng(request).actions.result(rid)

    return app


async def _run() -> None:  # pragma: no cover - started by __main__
    import uvicorn

    s = config.load()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(s),
            host=s.host,
            port=s.port,
            log_level="warning",
            proxy_headers=False,
            server_header=False,
            timeout_graceful_shutdown=2,
        )
    )
    await server.serve()


def _exit_quietly(signum: int, frame: object) -> None:  # pragma: no cover
    raise SystemExit(0)


def main() -> None:  # pragma: no cover
    # Ctrl+C and `docker stop` should end the app quietly. While it runs, uvicorn takes over
    # both signals, shuts down gracefully, then raises the same signal again. This handler
    # turns that repeat (or a signal that arrives before the server starts) into a normal
    # exit: no traceback, exit code 0, and the database is closed properly.
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _exit_quietly)
    asyncio.run(_run())
