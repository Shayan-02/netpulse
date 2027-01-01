import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import __version__
from .auth import (
    HASHER,
    FailureLimiter,
    Principal,
    audit,
    bootstrap,
    require_auth,
    require_operator,
    require_write_header,
    router,
)
from .config import Settings
from .coordinator import Coordinator
from .db import build_engine, build_session_factory
from .migrations import migrate
from .models import AlertEvent, CheckResult, Target
from .notifications import deliver_pending
from .schemas import (
    AlertEventOut,
    CheckResultOut,
    DependencyUpdate,
    TargetCreate,
    TargetOut,
    TargetUpdate,
)
from .topology import incidents, relationships, replace_upstreams

logger = logging.getLogger("netpulse")
PACKAGE_DIR = Path(__file__).resolve().parent


def get_db(request: Request):
    with request.app.state.session_factory() as session:
        yield session


DB = Annotated[Session, Depends(get_db)]
LIMIT = Annotated[int, Query(ge=1, le=500)]
READ = [Depends(require_auth)]
WRITE = [Depends(require_operator), Depends(require_write_header)]
ACTOR = Annotated[Principal, Depends(require_operator)]


async def scheduler_loop(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        try:
            await app.state.coordinator.cycle()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("A scheduler cycle failed; it will retry on the next tick")
        await asyncio.sleep(settings.poll_interval_seconds)


async def notification_loop(app):
    while True:
        try:
            await deliver_pending(app.state.session_factory, app.state.settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("Notification delivery cycle failed; it will retry")
        await asyncio.sleep(5)


def create_app(settings: Settings | None = None, *, demo: bool = False) -> FastAPI:
    if demo and settings is not None:
        raise ValueError("Demo mode requires isolated settings")
    # model_construct uses the class defaults, never environment settings or .env.
    config = (
        Settings.model_construct(database_url="sqlite:///:memory:", poller_enabled=False)
        if demo
        else settings or Settings()
    )
    engine = build_engine(config.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if config.notification_channels():
            # HTTPX INFO logs include URLs (potentially containing provider tokens).
            logging.getLogger("httpx").setLevel(logging.WARNING)
            logging.getLogger("httpcore").setLevel(logging.WARNING)
        migrate(engine)
        bootstrap(session_factory, config)
        if demo:
            from .demo import seed_demo

            seed_demo(session_factory)
        app.state.auth_limiter = FailureLimiter()
        app.state.dummy_hash = HASHER.hash("not-a-real-credential") if config.auth_enabled else ""
        app.state.coordinator = Coordinator(session_factory, config)
        app.state.topology_lock = asyncio.Lock()
        task = asyncio.create_task(scheduler_loop(app)) if config.poller_enabled else None
        delivery_task = (
            asyncio.create_task(notification_loop(app)) if config.notification_channels() else None
        )
        try:
            yield
        finally:
            for running in (task, delivery_task):
                if running is not None:
                    running.cancel()
                    with suppress(asyncio.CancelledError):
                        await running
            engine.dispose()

    app = FastAPI(
        title="NetPulse",
        description="Agentless monitoring for explicitly registered network targets and services.",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = config
    if demo:
        app.dependency_overrides[require_auth] = lambda: Principal("demo", "viewer", None)
    app.include_router(router)
    app.state.session_factory = session_factory
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")

    @app.middleware("http")
    async def security_headers(request, call_next):
        if demo and request.method not in {"GET", "HEAD"}:
            return JSONResponse({"detail": "Read-only demonstration"}, status_code=405)
        if demo and request.url.path in {"/login", "/docs"}:
            return RedirectResponse("/", status_code=303)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith("/static/") and request.url.path != "/healthz":
            # Never cache user-specific pages, topology, or credential responses.
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        if request.url.path.startswith("/api/auth"):
            # Never echo credential inputs in Pydantic error responses.
            return JSONResponse({"detail": "Invalid authentication request"}, status_code=422)
        from fastapi.exception_handlers import request_validation_exception_handler

        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        if (
            exc.status_code == 401
            and request.url.path == "/"
            and "text/html" in (request.headers.get("Accept", ""))
        ):
            return RedirectResponse("/login", status_code=303)
        from fastapi.exception_handlers import http_exception_handler

        return await http_exception_handler(request, exc)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        return templates.TemplateResponse(request=request, name="login.html", context={})

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/openapi.json", dependencies=READ, include_in_schema=False)
    def openapi():
        return JSONResponse(app.openapi())

    @app.get("/docs", dependencies=READ, include_in_schema=False)
    def docs():
        return get_swagger_ui_html(openapi_url="/openapi.json", title="NetPulse API")

    @app.get("/", response_class=HTMLResponse, dependencies=READ)
    def dashboard(request: Request):
        return templates.TemplateResponse(
            request=request, name="index.html", context={"demo": demo}
        )

    @app.get("/api/summary", dependencies=READ)
    def summary(db: DB):
        total = db.scalar(select(func.count()).select_from(Target)) or 0
        grouped = dict(
            db.execute(select(Target.status, func.count()).group_by(Target.status)).all()
        )
        return {
            "total": total,
            "up": grouped.get("up", 0),
            "down": grouped.get("down", 0),
            "unknown": grouped.get("unknown", 0),
        }

    @app.get("/api/targets", response_model=list[TargetOut], dependencies=READ)
    def list_targets(db: DB):
        return db.scalars(select(Target).order_by(Target.name.asc())).all()

    @app.post("/api/targets", response_model=TargetOut, status_code=201, dependencies=WRITE)
    def create_target(payload: TargetCreate, db: DB, actor: ACTOR):
        target = Target(**payload.model_dump())
        db.add(target)
        db.flush()
        audit(db, actor.username, "target.create", target.id)
        db.commit()
        db.refresh(target)
        return target

    @app.delete("/api/targets/{target_id}", status_code=204, dependencies=WRITE)
    async def delete_target(target_id: int, request: Request, actor: ACTOR):
        async with (
            request.app.state.topology_lock,
            request.app.state.coordinator.lock_for(target_id),
        ):
            with session_factory() as db:
                target = db.get(Target, target_id)
                if target is None:
                    raise HTTPException(status_code=404, detail="Target not found")
                db.delete(target)
                audit(db, actor.username, "target.delete", target_id)
                db.commit()
        return Response(status_code=204)

    @app.patch("/api/targets/{target_id}", response_model=TargetOut, dependencies=WRITE)
    async def update_target(target_id: int, payload: TargetUpdate, request: Request, actor: ACTOR):
        async with request.app.state.coordinator.lock_for(target_id):
            with session_factory() as db:
                target = db.get(Target, target_id)
                if target is None:
                    raise HTTPException(404, "Target not found")
                values = {key: getattr(target, key) for key in TargetCreate.model_fields}
                changes = payload.model_dump(exclude_unset=True)
                values.update(changes)
                if "kind" in changes and values["kind"] not in {"tcp", "tls", "snmp"}:
                    values["port"] = None
                try:
                    validated = TargetCreate.model_validate(values)
                except ValueError as exc:
                    raise HTTPException(422, "Invalid target configuration") from exc
                changed_endpoint = any(
                    getattr(target, k) != getattr(validated, k) for k in ("kind", "address", "port")
                )
                if changed_endpoint:
                    # Preserve the meaning of existing historical samples.
                    if db.scalar(
                        select(CheckResult.id).where(CheckResult.target_id == target_id).limit(1)
                    ):
                        raise HTTPException(
                            409, "Create a new monitor to change a measured endpoint"
                        )
                    target.status = "unknown"
                    target.last_checked_at = None
                    target.last_latency_ms = None
                    target.last_message = None
                for key, value in validated.model_dump().items():
                    setattr(target, key, value)
                audit(db, actor.username, "target.update", target_id)
                db.commit()
                return target

    @app.post("/api/targets/{target_id}/check", response_model=TargetOut, dependencies=WRITE)
    async def check_target(target_id: int, request: Request, actor: ACTOR):
        target = await request.app.state.coordinator.check(target_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Target not found")
        with session_factory() as db:
            audit(db, actor.username, "target.check", target_id)
            db.commit()
        return target

    @app.get("/api/topology", dependencies=READ)
    def topology(db: DB):
        return {
            "dependencies": [
                {"target_id": child, "upstream_id": parent}
                for child, parents in relationships(db).items()
                for parent in sorted(parents)
            ]
        }

    @app.put("/api/targets/{target_id}/dependencies", dependencies=WRITE)
    async def update_dependencies(
        target_id: int, payload: DependencyUpdate, request: Request, actor: ACTOR
    ):
        async with request.app.state.topology_lock:
            with session_factory() as db:
                try:
                    replace_upstreams(db, target_id, payload.upstream_ids)
                except LookupError as exc:
                    raise HTTPException(404, str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(409, str(exc)) from exc
                audit(db, actor.username, "target.dependencies", target_id)
                db.commit()
                return {"target_id": target_id, "upstream_ids": sorted(set(payload.upstream_ids))}

    @app.get("/api/incidents", dependencies=READ)
    def current_incidents(db: DB):
        return incidents(db)

    @app.get("/api/targets/{target_id}/statistics", dependencies=READ)
    def statistics(target_id: int, db: DB, limit: LIMIT = 100):
        if db.get(Target, target_id) is None:
            raise HTTPException(404, "Target not found")
        rows = db.scalars(
            select(CheckResult)
            .where(CheckResult.target_id == target_id)
            .order_by(CheckResult.id.desc())
            .limit(limit)
        ).all()
        conclusive = [row for row in rows if row.status in {"up", "down"}]
        latencies = sorted(row.latency_ms for row in rows if row.latency_ms is not None)
        return {
            "samples": len(rows),
            "conclusive": len(conclusive),
            "availability_percent": round(
                100 * sum(r.status == "up" for r in conclusive) / len(conclusive), 2
            )
            if conclusive
            else None,
            "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "p95_latency_ms": latencies[max(0, (95 * len(latencies) + 99) // 100 - 1)]
            if latencies
            else None,
        }

    @app.get(
        "/api/targets/{target_id}/history", response_model=list[CheckResultOut], dependencies=READ
    )
    def target_history(target_id: int, db: DB, limit: LIMIT = 100):
        if db.get(Target, target_id) is None:
            raise HTTPException(status_code=404, detail="Target not found")
        return db.scalars(
            select(CheckResult)
            .where(CheckResult.target_id == target_id)
            .order_by(CheckResult.id.desc())
            .limit(limit)
        ).all()

    @app.get("/api/alerts", response_model=list[AlertEventOut], dependencies=READ)
    def alerts(db: DB, limit: LIMIT = 50):
        rows = db.execute(
            select(AlertEvent, Target.name)
            .join(Target, Target.id == AlertEvent.target_id)
            .order_by(AlertEvent.id.desc())
            .limit(limit)
        ).all()
        return [
            AlertEventOut(
                id=event.id,
                target_id=event.target_id,
                target_name=name,
                kind=event.kind,
                message=event.message,
                created_at=event.created_at,
            )
            for event, name in rows
        ]

    return app


def create_demo_app() -> FastAPI:
    return create_app(demo=True)


def __getattr__(name):
    # Preserve the public netpulse.main:app ASGI entry point, but do not load a
    # real .env or create its database directory when importing the demo factory.
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
