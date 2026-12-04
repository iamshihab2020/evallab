from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.deps import check_auth_settings
from src.routes import (
    agents,
    auth,
    calibration,
    debug,
    health,
    imports,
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


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    check_auth_settings()
    # Idempotent: each seed checks for an existing test set by name. Safe to
    # call on every cold start; runs against the same DB Render is wired to.
    await auto_seed_on_startup()
    await heal_orphaned_runs()
    yield


app = FastAPI(title="EvalLab API", version="1.0.0", lifespan=lifespan)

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
app.include_router(swaps.router, prefix="/api/v1")
app.include_router(calibration.router, prefix="/api/v1")
app.include_router(studies.router, prefix="/api/v1")
app.include_router(usage.router, prefix="/api/v1")
