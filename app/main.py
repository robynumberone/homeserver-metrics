import asyncio
import contextlib
import logging
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Body, Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import softbox, store
from app.config import Settings, get_settings
from app.db import get_engine, get_session
from app.schemas import History, IngestResult, Latest, SampleIn, SoftboxChange, SoftboxState

log = logging.getLogger("uvicorn.error")
STATIC = Path(__file__).parent / "static"
PRUNE_INTERVAL = 6 * 60 * 60

Db = Annotated[Session, Depends(get_session)]
Config = Annotated[Settings, Depends(get_settings)]


def _prune() -> int:
    with Session(get_engine()) as session:
        return store.prune(session, get_settings().retention_days, datetime.now(UTC))


async def _prune_forever() -> None:
    while True:
        try:
            deleted = await asyncio.to_thread(_prune)
            log.info("Cleanup: deleted %s old samples", deleted)
        except SQLAlchemyError:
            log.exception("Cleanup failed, will retry later")
        await asyncio.sleep(PRUNE_INTERVAL)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_prune_forever())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Homeserver Metrics", lifespan=lifespan)


def require_token(
    config: Config,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> None:
    given = credentials.credentials if credentials else ""
    if not secrets.compare_digest(given.encode(), config.ingest_token.encode()):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Missing or invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.post(
    "/api/samples",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_token)],
)
def ingest(
    db: Db, samples: Annotated[list[SampleIn], Body(min_length=1, max_length=500)]
) -> IngestResult:
    return IngestResult(stored=store.save(db, samples))


@app.get("/api/latest")
def get_latest(db: Db) -> Latest:
    sample = store.latest(db)
    if sample is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No samples yet")
    age = (datetime.now(UTC) - sample.ts).total_seconds()
    return Latest(
        ts=sample.ts,
        age_seconds=max(age, 0),
        cpu_percent=sample.cpu_percent,
        mem_used=sample.mem_used,
        mem_total=sample.mem_total,
        disk_used=sample.disk_used,
        disk_total=sample.disk_total,
        temp_c=sample.temp_c,
        boot_time=sample.boot_time,
    )


@app.get("/api/history")
def get_history(db: Db, range: store.Range = store.Range.DAY) -> History:
    _, step = store.RANGES[range]
    return History(
        bucket_seconds=int(step.total_seconds()),
        points=store.history(db, range, datetime.now(UTC)),
    )


@app.exception_handler(softbox.NotAvailable)
def softbox_not_available(_: Request, __: softbox.NotAvailable) -> JSONResponse:
    return JSONResponse({"detail": "Softbox not available"}, status.HTTP_503_SERVICE_UNAVAILABLE)


@app.exception_handler(softbox.Failed)
def softbox_failed(_: Request, __: softbox.Failed) -> JSONResponse:
    return JSONResponse({"detail": "Softbox did not respond"}, status.HTTP_502_BAD_GATEWAY)


@app.get("/api/softbox")
def get_softbox(config: Config) -> SoftboxState:
    return softbox.state(config.softbox_socket)


@app.put("/api/softbox")
def change_softbox(config: Config, wanted: SoftboxChange) -> SoftboxState:
    return softbox.change(config.softbox_socket, wanted)


@app.get("/healthz")
def healthz(db: Db, config: Config) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1 FROM samples LIMIT 1"))
    except SQLAlchemyError as exc:
        log.warning("Health check: database not ready (%s)", type(exc).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database not ready") from exc
    return {"status": "ok", "version": config.app_version}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
