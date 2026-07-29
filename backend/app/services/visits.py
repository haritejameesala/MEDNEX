from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Visit
from app.schemas import VisitCreate, VisitUpdate


async def list_visits(*, db: AsyncSession, skip: int = 0, limit: int = 100) -> list[Visit]:
    result = await db.execute(select(Visit).offset(skip).limit(limit))
    return list(result.scalars().all())


async def get_visit(*, db: AsyncSession, visit_id: UUID) -> Visit | None:
    return await db.get(Visit, visit_id)


async def create_visit(*, db: AsyncSession, payload: VisitCreate) -> Visit:
    visit = Visit(**payload.model_dump())
    db.add(visit)
    await db.commit()
    await db.refresh(visit)
    return visit


async def update_visit(*, db: AsyncSession, visit_id: UUID, payload: VisitUpdate) -> Visit:
    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(visit, field, value)

    await db.commit()
    await db.refresh(visit)
    return visit


async def delete_visit(*, db: AsyncSession, visit_id: UUID) -> None:
    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    await db.delete(visit)
    await db.commit()
