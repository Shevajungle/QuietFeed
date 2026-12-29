from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from secrets import compare_digest
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core import __version__
from core.alerts import Bell
from core.benchmark import benchmark
from core.config import Settings, node_token
from core.engines import Analyzer, EngineError
from core.pipeline import Pipeline
from core.reader import register
from core.storage import Storage
from schemas import CortisolReport, Digest, RawItem, Receipt, protocol

bearer = HTTPBearer(auto_error=False)


def utcnow() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None,
    clock: Callable[[], datetime] = utcnow,
    transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or Settings.from_env()
        profile = config.profile()
        app.state.token = node_token(config.data_dir)
        app.state.config = config
        store = Storage(config.data_dir)
        app.state.bell = Bell(store)
        with httpx.Client(
            timeout=config.engine_timeout,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            app.state.pipeline = Pipeline(store, profile, Analyzer(config, client), clock)
            yield

    app = FastAPI(title="QuietFeed", version=__version__, lifespan=lifespan)
    capacity = BoundedSemaphore(2)

    def authorized(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    ) -> Pipeline:
        if credentials is None or not compare_digest(
            credentials.credentials.encode(), app.state.token.encode()
        ):
            raise HTTPException(401, "Нужен ключ узла", headers={"WWW-Authenticate": "Bearer"})
        return app.state.pipeline

    def analysis_slot() -> Iterator[None]:
        if not capacity.acquire(blocking=False):
            raise HTTPException(429, "Фильтр занят", headers={"Retry-After": "5"})
        try:
            yield
        finally:
            capacity.release()

    @app.middleware("http")
    async def limits(request: Request, call_next):
        if request.method in {"POST", "PUT"} and (
            request.url.path.rstrip("/").startswith(("/reader/programs", "/dev/programs"))
            or request.url.path.rstrip("/")
            in {
                "/ingest",
                "/reader/preferences",
                "/reader/decisions/lookup",
                "/dev/config",
                "/reader/commands",
                "/dev/commands",
                "/alerts",
                "/alerts/verified",
            }
        ):
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return JSONResponse({"detail": "Требуется Content-Length"}, status_code=411)
            if len(length) > 8 or int(length) > 65536:
                return JSONResponse({"detail": "Допустимо до 64 КиБ"}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path in {"/", "/developer", "/programs"}:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"
            )
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Не возвращаем введённый текст и заголовки целиком при ошибке.
        errors = [{k: e[k] for k in ("loc", "msg", "type")} for e in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(EngineError)
    async def engine_error(request: Request, exc: EngineError):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/protocol")
    def contracts() -> dict[str, dict]:
        return protocol()

    @app.post("/ingest", response_model=Receipt)
    def ingest(
        item: RawItem,
        response: Response,
        pipeline: Annotated[Pipeline, Depends(authorized)],
        slot: Annotated[None, Depends(analysis_slot)],
    ) -> Receipt:
        ref = uuid4().hex
        receipt = pipeline.ingest(item, decision_id=ref)
        response.headers["X-QuietFeed-Decision"] = ref
        return receipt

    @app.get("/digest", response_model=Digest)
    def digest(pipeline: Annotated[Pipeline, Depends(authorized)]) -> Digest:
        return pipeline.digest()

    @app.get("/cortisol", response_model=CortisolReport)
    def baseline(pipeline: Annotated[Pipeline, Depends(authorized)]) -> CortisolReport:
        """Локальный контрольный прогон без обращения к сети."""
        return benchmark("rules", pipeline.evaluate_baseline)

    @app.post("/cortisol", response_model=CortisolReport)
    def cortisol(
        pipeline: Annotated[Pipeline, Depends(authorized)],
        slot: Annotated[None, Depends(analysis_slot)],
        scope: Literal["pipeline", "engine"] = "pipeline",
    ) -> CortisolReport:
        """Проверить настроенный конвейер или отдельно движок. Возможны платные запросы."""
        evaluate = pipeline.evaluate_case if scope == "pipeline" else pipeline.evaluate_engine
        return benchmark(pipeline.analyzer.settings.engine, evaluate)

    register(app, authorized)
    return app


app = create_app()
