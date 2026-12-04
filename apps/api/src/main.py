from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.config import settings
from src.deps import check_auth_settings
from src.routes import (
    agents,
    auth,
    calibration,
    debug,
    health,
    imports,
    retirements,
    rubrics,
    runs,
    seeds,
    studies,
    swaps,
    test_cases,
    test_sets,
    usage,
)
from src.routes.runs import heal_orphaned_runs
from src.seeds.load_all import auto_seed_on_startup
from src.services.retirements import shipped as retirement_list


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    check_auth_settings()
    # A malformed retirement entry stops the API here, not at the first run.
    retirement_list()
    # Idempotent: each seed checks for an existing test set by name. Safe to
    # call on every cold start; runs against the same DB Render is wired to.
    await auto_seed_on_startup()
    await heal_orphaned_runs()
    yield


app = FastAPI(title="EvalLab API", version="1.0.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's default 422 echoes each rejected value back as ``input``. A
    request with an endpoint carries its key, so keep where and why only."""
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(safe_errors(exc))})


def safe_errors(exc: RequestValidationError) -> list[dict[str, object]]:
    return [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in exc.errors()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(test_sets.router, prefix="/api/v1")
app.include_router(test_cases.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(seeds.router, prefix="/api/v1")
app.include_router(debug.router, prefix="/api/v1")
app.include_router(rubrics.router, prefix="/api/v1")
app.include_router(runs.router, prefix="/api/v1")
app.include_router(imports.router, prefix="/api/v1")
app.include_router(retirements.router, prefix="/api/v1")
app.include_router(swaps.router, prefix="/api/v1")
app.include_router(calibration.router, prefix="/api/v1")
app.include_router(studies.router, prefix="/api/v1")
app.include_router(usage.router, prefix="/api/v1")
