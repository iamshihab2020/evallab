"""The model retirement list, and the agents and judges it applies to.

The list itself is a file kept by hand (``src/data/retirements.json``); this
route reads it and matches it against the database (services/retirements.py).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import get_db
from src.deps import verify_api_key
from src.models import Agent, AgentVersion, Run
from src.schemas import Retirements
from src.services.retirements import AgentRow, RunRow, build, shipped, today_utc

router = APIRouter(
    prefix="/retirements", tags=["retirements"], dependencies=[Depends(verify_api_key)]
)


@router.get("", response_model=Retirements)
async def list_retirements(db: AsyncSession = Depends(get_db)) -> Retirements:
    """Every listed retirement, and which agents and judges fall under one.

    Reads two narrow column sets, not whole rows: every agent, and every run's
    model, judge and frozen cases, newest first.
    """
    agents = [
        AgentRow(id=r.id, name=r.name, kind=r.kind, provider=r.provider, model=r.model)
        for r in await db.execute(
            select(Agent.id, Agent.name, Agent.kind, Agent.provider, Agent.model)
        )
    ]
    runs = [
        RunRow(
            id=r.id,
            agent_id=r.agent_id,
            status=r.status,
            model=r.model,
            judge_model=r.judge_model,
            judge_rubric_id=r.judge_rubric_id,
            snapshot_id=r.test_set_snapshot_id,
            endpoint=r.agent_endpoint,
        )
        for r in await db.execute(
            select(
                Run.id,
                Run.agent_id,
                Run.status,
                AgentVersion.model,
                Run.judge_model,
                Run.judge_rubric_id,
                Run.test_set_snapshot_id,
                Run.agent_endpoint,
            )
            .join(AgentVersion, AgentVersion.id == Run.agent_version_id, isouter=True)
            .order_by(Run.started_at.desc())
        )
    ]
    return build(shipped(), agents, runs, today_utc())
