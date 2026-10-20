import asyncio
import uuid
from datetime import date

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
from app.models import AuditLog, AuditLogImmutableError, Document, Patient, User


def _memory_engine():
    return create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_sqlite_create_all_and_uuid_json_roundtrip():
    async def _run() -> None:
        engine = _memory_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)

        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = User(
                email="owner@example.com",
                password_hash="hash",
                full_name="Owner",
                role="patient",
            )
            session.add(user)
            await session.flush()
            patient = Patient(
                owner_user_id=user.id,
                full_name="Pat",
                date_of_birth=date(1990, 1, 1),
                gender="male",
            )
            session.add(patient)
            await session.flush()
            document = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://x",
                file_data=None,
                original_filename="labs.pdf",
                mime_type="application/pdf",
                extracted_entities={"tests": ["HbA1c"]},
            )
            session.add(document)
            await session.flush()
            audit = AuditLog(
                user_id=user.id,
                patient_id=patient.id,
                action="create",
                resource_type="document",
                resource_id=document.id,
                intake_modality="ocr",
            )
            session.add(audit)
            await session.commit()
            await session.refresh(user)
            await session.refresh(document)
            await session.refresh(audit)
            assert isinstance(user.id, uuid.UUID)
            assert document.extracted_entities == {"tests": ["HbA1c"]}
            assert document.file_data is None
            assert audit.action == "create"
            audit_id = audit.id

            audit.action = "update"
            with pytest.raises(AuditLogImmutableError):
                await session.flush()
            await session.rollback()

        async with factory() as session:
            row = await session.get(AuditLog, audit_id)
            assert row is not None
            await session.delete(row)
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

        async with engine.connect() as conn:
            result = await conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            )
            tables = {row[0] for row in result.fetchall()}
            visit_cols = await conn.execute(text("PRAGMA table_info(visits)"))
            visit_col_names = {row[1] for row in visit_cols.fetchall()}
            doc_cols = await conn.execute(text("PRAGMA table_info(documents)"))
            file_data_null = {
                row[1]: not row[3] for row in doc_cols.fetchall()
            }
            audit_cols = await conn.execute(text("PRAGMA table_info(audit_log)"))
            audit_col_names = {row[1] for row in audit_cols.fetchall()}
        assert "users" in tables
        assert "patients" in tables
        assert "documents" in tables
        assert "visits" in tables
        assert "audit_log" in tables
        assert "intake_modality" in visit_col_names
        assert file_data_null["file_data"] is True
        assert audit_col_names == {
            "id",
            "user_id",
            "patient_id",
            "action",
            "resource_type",
            "resource_id",
            "intake_modality",
            "created_at",
        }
        await engine.dispose()

    asyncio.run(_run())


def test_schema_compat_makes_existing_file_data_nullable():
    async def _run() -> None:
        engine = _memory_engine()
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "CREATE TABLE documents ("
                    "id CHAR(36) NOT NULL PRIMARY KEY, "
                    "file_url TEXT NOT NULL, "
                    "file_data BLOB NOT NULL"
                    ")"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO documents (id, file_url, file_data) "
                    "VALUES ('00000000-0000-0000-0000-000000000001', 'local://x', x'25504446')"
                )
            )
            await conn.run_sync(ensure_visit_intake_columns)
            pragma = await conn.execute(text("PRAGMA table_info(documents)"))
            cols = {row[1]: row for row in pragma.fetchall()}
            assert cols["file_data"][3] == 0
            await conn.execute(
                text(
                    "INSERT INTO documents (id, file_url, file_data) "
                    "VALUES ('00000000-0000-0000-0000-000000000002', 'local://y', NULL)"
                )
            )
            tables = await conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            )
            assert "audit_log" in {row[0] for row in tables.fetchall()}
        await engine.dispose()

    asyncio.run(_run())
