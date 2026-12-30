import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from secrets import compare_digest

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import Base, build_engine, build_session_factory
from .models import CheckResult, Target
from .schemas import CheckResultOut, TargetCreate, TargetOut
from .services import perform_check, target_is_due

logger = logging.getLogger("netpulse")
security = HTTPBasic(auto_error=False)
PACKAGE_DIR = Path(__file__).resolve().parent


def require_auth(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(security),
) -> None:
    settings: Settings = request.app.state.settings
    if not settings.auth_enabled:
        return
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required", headers={"WWW-Authenticate": "Basic"})
    valid_user = compare_digest(credentials.username, settings.username)
    valid_password = compare_digest(credentials.password, settings.password)
    if not (valid_user and valid_password):
        raise HTTPException(status_code=401, detail="Invalid credentials", headers={"WWW-Authenticate": "Basic"})


def get_db(request: Request):
    with request.app.state.session_factory() as session:
        yield session


async def scheduler_loop(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        try:
            with app.state.session_factory() as db:
                targets = db.scalars(select(Target).where(Target.enabled.is_(True))).all()
                now = datetime.now(timezone.utc)
                for target in targets:
                    if target_is_due(target, now):
                        await perform_check(db, target, settings.request_timeout_seconds)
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
        task = asyncio.create_task(scheduler_loop(app)) if config.poller_enabled else None
        yield
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        engine.dispose()

    app = FastAPI(
        title="NetPulse",
        description="Agentless monitoring for explicitly registered network targets and services.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = config
    app.state.session_factory = session_factory
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_auth)])
    def dashboard(request: Request):
        return templates.TemplateResponse(request=request, name="index.html", context={})

    @app.get("/api/summary", dependencies=[Depends(require_auth)])
    def summary(db: Session = Depends(get_db)):
        total = db.scalar(select(func.count()).select_from(Target)) or 0
        grouped = dict(db.execute(select(Target.status, func.count()).group_by(Target.status)).all())
        return {
            "total": total,
            "up": grouped.get("up", 0),
            "down": grouped.get("down", 0),
            "unknown": grouped.get("unknown", 0),
        }

    @app.get("/api/targets", response_model=list[TargetOut], dependencies=[Depends(require_auth)])
    def list_targets(db: Session = Depends(get_db)):
        return db.scalars(select(Target).order_by(Target.name.asc())).all()

    @app.post("/api/targets", response_model=TargetOut, status_code=201, dependencies=[Depends(require_auth)])
    def create_target(payload: TargetCreate, db: Session = Depends(get_db)):
        target = Target(**payload.model_dump())
        db.add(target)
        db.commit()
        db.refresh(target)
        return target

    @app.delete("/api/targets/{target_id}", status_code=204, dependencies=[Depends(require_auth)])
    def delete_target(target_id: int, db: Session = Depends(get_db)):
        target = db.get(Target, target_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Target not found")
        db.delete(target)
        db.commit()
        return Response(status_code=204)

    @app.post("/api/targets/{target_id}/check", response_model=TargetOut, dependencies=[Depends(require_auth)])
    async def check_target(target_id: int, request: Request, db: Session = Depends(get_db)):
        target = db.get(Target, target_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Target not found")
        return await perform_check(db, target, request.app.state.settings.request_timeout_seconds)

    @app.get("/api/targets/{target_id}/history", response_model=list[CheckResultOut], dependencies=[Depends(require_auth)])
    def target_history(target_id: int, limit: int = 100, db: Session = Depends(get_db)):
        if not 1 <= limit <= 500:
            raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
        if db.get(Target, target_id) is None:
            raise HTTPException(status_code=404, detail="Target not found")
        statement = (
            select(CheckResult)
            .where(CheckResult.target_id == target_id)
            .order_by(CheckResult.checked_at.desc())
            .limit(limit)
        )
        return db.scalars(statement).all()

    return app


app = create_app()
