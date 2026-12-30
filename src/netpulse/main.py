import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import __version__
from .config import Settings
from .db import Base, build_engine, build_session_factory
from .models import AlertEvent, CheckResult, Target
from .schemas import AlertEventOut, CheckResultOut, TargetCreate, TargetOut
from .services import perform_check

logger = logging.getLogger("netpulse")
security = HTTPBasic(auto_error=False)
PACKAGE_DIR = Path(__file__).resolve().parent


def require_auth(
    request: Request,
    credentials: Annotated[HTTPBasicCredentials | None, Depends(security)],
) -> None:
    settings: Settings = request.app.state.settings
    if not settings.auth_enabled:
        return
    headers = {"WWW-Authenticate": "Basic"}
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required", headers=headers)
    valid_user = compare_digest(credentials.username.encode(), settings.username.encode())
    valid_password = compare_digest(credentials.password.encode(), settings.password.encode())
    if not (valid_user and valid_password):
        raise HTTPException(status_code=401, detail="Invalid credentials", headers=headers)


def require_write_header(
    x_netpulse_request: Annotated[str | None, Header()] = None,
) -> None:
    # A cross-origin browser cannot send this header without a CORS preflight.
    if x_netpulse_request != "1":
        raise HTTPException(status_code=403, detail="Set X-NetPulse-Request: 1 for writes")


def get_db(request: Request):
    with request.app.state.session_factory() as session:
        yield session


DB = Annotated[Session, Depends(get_db)]
LIMIT = Annotated[int, Query(ge=1, le=500)]
READ = [Depends(require_auth)]
WRITE = [Depends(require_auth), Depends(require_write_header)]


async def scheduler_loop(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        try:
            with app.state.session_factory() as db:
                ids = db.scalars(select(Target.id).where(Target.enabled.is_(True))).all()
            for target_id in ids:
                async with app.state.check_lock:
                    await perform_check(
                        app.state.session_factory,
                        target_id,
                        settings.request_timeout_seconds,
                        settings.history_limit,
                        only_if_due=True,
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("A scheduler cycle failed; it will retry on the next tick")
        await asyncio.sleep(settings.poll_interval_seconds)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    engine = build_engine(config.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(bind=engine)
        app.state.check_lock = asyncio.Lock()
        task = asyncio.create_task(scheduler_loop(app)) if config.poller_enabled else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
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
    app.state.session_factory = session_factory
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")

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
        return templates.TemplateResponse(request=request, name="index.html", context={})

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
    def create_target(payload: TargetCreate, db: DB):
        target = Target(**payload.model_dump())
        db.add(target)
        db.commit()
        db.refresh(target)
        return target

    @app.delete("/api/targets/{target_id}", status_code=204, dependencies=WRITE)
    async def delete_target(target_id: int, request: Request):
        async with request.app.state.check_lock:
            with session_factory() as db:
                target = db.get(Target, target_id)
                if target is None:
                    raise HTTPException(status_code=404, detail="Target not found")
                db.delete(target)
                db.commit()
        return Response(status_code=204)

    @app.post("/api/targets/{target_id}/check", response_model=TargetOut, dependencies=WRITE)
    async def check_target(target_id: int, request: Request):
        async with request.app.state.check_lock:
            target = await perform_check(
                session_factory,
                target_id,
                config.request_timeout_seconds,
                config.history_limit,
            )
        if target is None:
            raise HTTPException(status_code=404, detail="Target not found")
        return target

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


app = create_app()
