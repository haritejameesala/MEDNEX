from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Visit
from app.schemas import VisitCreate, VisitResponse, VisitUpdate
from app.services.visits import (
    create_visit,
    delete_visit,
    get_visit,
    list_visits,
    update_visit,
)

router = APIRouter(prefix="/visits", tags=["visits"])


@router.get("", response_model=list[VisitResponse])
async def read_visits(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Visit]:
    return await list_visits(db=db, skip=skip, limit=limit)


@router.post("", response_model=VisitResponse, status_code=status.HTTP_201_CREATED)
async def create_visit_route(payload: VisitCreate, db: AsyncSession = Depends(get_db)) -> Visit:
    return await create_visit(db=db, payload=payload)


@router.get("/{visit_id}", response_model=VisitResponse)
async def read_visit(visit_id: UUID, db: AsyncSession = Depends(get_db)) -> Visit:
    visit = await get_visit(db=db, visit_id=visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")
    return visit


@router.put("/{visit_id}", response_model=VisitResponse)
async def update_visit_route(visit_id: UUID, payload: VisitUpdate, db: AsyncSession = Depends(get_db)) -> Visit:
    return await update_visit(db=db, visit_id=visit_id, payload=payload)


@router.delete("/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_visit_route(visit_id: UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await delete_visit(db=db, visit_id=visit_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
