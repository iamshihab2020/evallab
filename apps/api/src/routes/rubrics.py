"""Judge rubric endpoints: list, read, and append a new version.

Rubrics are append-only — there is no PUT and no DELETE. Editing one in place
would silently redefine every score that referenced it, which is the exact bug
this table exists to prevent.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import get_db
from src.deps import verify_api_key
from src.models import JudgeRubric
from src.schemas import JudgeRubricCreate, JudgeRubricRead

router = APIRouter(
    prefix="/rubrics",
    tags=["rubrics"],
    dependencies=[Depends(verify_api_key)],
)

# Rendered into the system prompt by services/judge.py. A template without it
# still scores, but silently drops the test set's domain context, which is the
# kind of failure that shows up as an unexplained kappa drop weeks later.
DOMAIN_CONTEXT_PLACEHOLDER = "__DOMAIN_CONTEXT_BLOCK__"


@router.get("", response_model=list[JudgeRubricRead])
async def list_rubrics(db: AsyncSession = Depends(get_db)) -> list[JudgeRubricRead]:
    stmt = select(JudgeRubric).order_by(JudgeRubric.version.desc())
    rows = (await db.execute(stmt)).scalars().all()
    return [JudgeRubricRead.model_validate(r) for r in rows]


@router.post("", response_model=JudgeRubricRead, status_code=status.HTTP_201_CREATED)
async def create_rubric(
    body: JudgeRubricCreate,
    db: AsyncSession = Depends(get_db),
) -> JudgeRubricRead:
    """Append the next rubric version. The version number is assigned here."""
    if DOMAIN_CONTEXT_PLACEHOLDER not in body.system_template:
        raise HTTPException(
            422,
            f"system_template must contain the {DOMAIN_CONTEXT_PLACEHOLDER} placeholder, "
            "or the test set's domain context will be silently dropped from the prompt.",
        )

    highest = await db.scalar(select(func.max(JudgeRubric.version)))
    rubric = JudgeRubric(
        version=(highest or 0) + 1,
        name=body.name,
        system_template=body.system_template,
        dimensions=body.dimensions,
        note=body.note,
    )
    db.add(rubric)
    await db.commit()
    await db.refresh(rubric)
    return JudgeRubricRead.model_validate(rubric)


@router.get("/{rubric_id}", response_model=JudgeRubricRead)
async def get_rubric(
    rubric_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> JudgeRubricRead:
    rubric = await db.get(JudgeRubric, rubric_id)
    if rubric is None:
        raise HTTPException(404, "Judge rubric not found")
    return JudgeRubricRead.model_validate(rubric)
