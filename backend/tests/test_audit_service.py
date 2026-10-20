"""Insert-only audit helper: IDs and action labels, never PHI text."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from datetime import date

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
from app.models import AuditLog, AuditLogImmutableError, Patient, User
from app.services.audit import record_audit


def _memory_engine():
    return create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_record_audit_signature_has_no_phi_fields() -> None:
    params = inspect.signature(record_audit).parameters
    forbidden = {
        "message",
        "text",
        "transcript",
        "name",
        "full_name",
        "ocr_text",
        "question",
        "answer",
    }
    assert forbidden.isdisjoint(params.keys())


def test_record_audit_inserts_ids_only() -> None:
    async def _run() -> None:
        engine = _memory_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = User(
                email="auditor@example.com",
                password_hash="hash",
                full_name="Owner Name",
                role="patient",
            )
            session.add(user)
            await session.flush()
            patient = Patient(
                owner_user_id=user.id,
                full_name="Secret Patient",
                date_of_birth=date(1990, 1, 1),
                gender="female",
            )
            session.add(patient)
            await session.flush()
            row = await record_audit(
                session,
                user=user,
                patient_id=patient.id,
                action="create",
                resource_type="patient",
                resource_id=patient.id,
                intake_modality="ocr",
            )
            await session.commit()
            stored = await session.get(AuditLog, row.id)
            assert stored is not None
            assert stored.user_id == user.id
            assert stored.patient_id == patient.id
            assert stored.resource_id == patient.id
            assert stored.action == "create"
            assert stored.resource_type == "patient"
            assert stored.intake_modality == "ocr"
            assert "Secret Patient" not in stored.action
            assert "Secret Patient" not in stored.resource_type
        await engine.dispose()

    asyncio.run(_run())


def test_record_audit_allows_delete_action_without_phi() -> None:
    async def _run() -> None:
        engine = _memory_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = User(
                email="doc@example.com",
                password_hash="hash",
                full_name="Dr Name",
                role="doctor",
            )
            session.add(user)
            await session.flush()
            patient = Patient(
                owner_user_id=user.id,
                full_name="Hidden",
                date_of_birth=date(1988, 2, 2),
                gender="male",
            )
            session.add(patient)
            await session.flush()
            visit_id = uuid.uuid4()
            await record_audit(
                session,
                user=user,
                patient_id=patient.id,
                action="delete",
                resource_type="visit",
                resource_id=visit_id,
            )
            await session.commit()
            rows = (await session.execute(select(AuditLog))).scalars().all()
            assert len(rows) == 1
            assert rows[0].action == "delete"
            assert rows[0].resource_id == visit_id
        await engine.dispose()

    asyncio.run(_run())


def test_audit_log_update_and_delete_raise() -> None:
    async def _run() -> None:
        engine = _memory_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = User(
                email="lock@example.com",
                password_hash="hash",
                full_name="Owner Name",
                role="patient",
            )
            session.add(user)
            await session.flush()
            patient = Patient(
                owner_user_id=user.id,
                full_name="Secret Patient",
                date_of_birth=date(1990, 1, 1),
                gender="female",
            )
            session.add(patient)
            await session.flush()
            row = await record_audit(
                session,
                user=user,
                patient_id=patient.id,
                action="create",
                resource_type="patient",
                resource_id=patient.id,
            )
            await session.commit()
            audit_id = row.id

        async with factory() as session:
            stored = await session.get(AuditLog, audit_id)
            assert stored is not None
            stored.action = "update"
            with pytest.raises(AuditLogImmutableError):
                await session.flush()
            await session.rollback()

        async with factory() as session:
            stored = await session.get(AuditLog, audit_id)
            await session.delete(stored)
            with pytest.raises(AuditLogImmutableError):
                await session.flush()
            await session.rollback()

        async with factory() as session:
            with pytest.raises(AuditLogImmutableError):
                await session.execute(
                    update(AuditLog).where(AuditLog.id == audit_id).values(action="update")
                )
            with pytest.raises(AuditLogImmutableError):
                await session.execute(delete(AuditLog).where(AuditLog.id == audit_id))
        await engine.dispose()

    asyncio.run(_run())
