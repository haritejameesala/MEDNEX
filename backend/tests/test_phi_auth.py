"""JWT gate, patient-role scoping, and audit on PHI HTTP routes."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core import qdrant as qdrant_mod

qdrant_mod.get_client = MagicMock(return_value=MagicMock())

from app.api.v1 import (  # noqa: E402
    auth_router,
    chat_router,
    doctors_router,
    documents_router,
    drug_interactions_router,
    hospitals_router,
    patients_router,
    rag_router,
    reports_router,
    stt_router,
    summary_router,
    timeline_router,
    visits_router,
    xray_router,
)
from app.core.database import get_db  # noqa: E402
from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
from app.models import AuditLog, Document, Patient, PatientConsent, User
from app.services.documents import DocumentUploadService

PHI_NAME = "ZaraNightingale"
PASSWORD = "password1"


def _build_app(factory: async_sessionmaker[AsyncSession], engine) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)
        yield

    app = FastAPI(lifespan=lifespan)

    async def override_get_db():
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    prefix = "/api/v1"
    for router in (
        auth_router,
        patients_router,
        hospitals_router,
        doctors_router,
        visits_router,
        documents_router,
        chat_router,
        summary_router,
        timeline_router,
        xray_router,
        rag_router,
        reports_router,
        drug_interactions_router,
        stt_router,
    ):
        app.include_router(router, prefix=prefix)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"message": "ok"}

    return app


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.setattr("app.services.auth.get_password_hash", lambda password: f"hashed:{password}")
    monkeypatch.setattr(
        "app.services.auth.verify_password",
        lambda plain, hashed: hashed == f"hashed:{plain}",
    )
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fk(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    app = _build_app(factory, engine)
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, factory=factory)
    engine.sync_engine.dispose()


def _register(client: TestClient, email: str, role: str, name: str = "User") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": name,
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _set_role(factory: async_sessionmaker[AsyncSession], user_id: str, role: str) -> None:
    async def _run() -> None:
        async with factory() as session:
            row = await session.get(User, uuid.UUID(user_id))
            assert row is not None
            row.role = role
            await session.commit()

    asyncio.run(_run())


def _auth_user(
    api: SimpleNamespace,
    role: str,
    email: str | None = None,
    name: str = "User",
) -> tuple[dict, dict[str, str]]:
    email = email or f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    user = _register(api.client, email, role, name)
    if role.lower() in {"admin", "doctor"}:
        _set_role(api.factory, user["id"], role)
        user = {**user, "role": role}
    return user, _login(api.client, email)


def _create_patient(
    client: TestClient,
    headers: dict[str, str],
    owner_user_id: str,
    full_name: str = PHI_NAME,
    linked_user_id: str | None = None,
) -> dict:
    payload = {
        "owner_user_id": owner_user_id,
        "full_name": full_name,
        "date_of_birth": "1991-04-04",
        "gender": "female",
    }
    if linked_user_id is not None:
        payload["linked_user_id"] = linked_user_id
    response = client.post("/api/v1/patients", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _grant_ai_consent(factory: async_sessionmaker[AsyncSession], patient_id: str, user_id: str) -> None:
    async def _run() -> None:
        async with factory() as session:
            consent = await session.scalar(
                select(PatientConsent).where(PatientConsent.patient_id == uuid.UUID(patient_id))
            )
            if consent is None:
                consent = PatientConsent(
                    patient_id=uuid.UUID(patient_id),
                    granted_by_user_id=uuid.UUID(user_id),
                    ai_processing_allowed=True,
                )
                session.add(consent)
            else:
                consent.ai_processing_allowed = True
            await session.commit()

    asyncio.run(_run())


def _audit_rows(factory: async_sessionmaker[AsyncSession]) -> list[AuditLog]:
    async def _load() -> list[AuditLog]:
        async with factory() as session:
            result = await session.execute(select(AuditLog))
            return list(result.scalars().all())

    return asyncio.run(_load())


async def _get_patient(factory: async_sessionmaker[AsyncSession], patient_id: uuid.UUID) -> Patient | None:
    async with factory() as session:
        return await session.get(Patient, patient_id)


def _assert_no_phi(response) -> None:
    body = response.text
    assert PHI_NAME not in body
    assert "1991-04-04" not in body


@pytest.mark.parametrize(
    "method,path,json_body",
    [
        ("GET", "/api/v1/patients", None),
        ("GET", "/api/v1/visits", None),
        ("GET", "/api/v1/doctors", None),
        ("GET", "/api/v1/hospitals", None),
        ("GET", "/api/v1/rag/status", None),
        ("GET", f"/api/v1/patients/{uuid.uuid4()}", None),
        ("GET", f"/api/v1/timeline/patients/{uuid.uuid4()}", None),
        ("GET", f"/api/v1/summary/patients/{uuid.uuid4()}/doctor", None),
        ("GET", f"/api/v1/summary/patients/{uuid.uuid4()}/patient", None),
        ("GET", f"/api/v1/drug-interactions/patients/{uuid.uuid4()}", None),
        ("GET", f"/api/v1/reports/patients/{uuid.uuid4()}/explain?report_type=lab", None),
        ("POST", f"/api/v1/chat/patients/{uuid.uuid4()}", {"question": "hello"}),
        ("POST", f"/api/v1/rag/patients/{uuid.uuid4()}/ask", {"question": "hello"}),
        (
            "POST",
            "/api/v1/rag/query",
            {"patient_id": str(uuid.uuid4()), "question": "hello"},
        ),
        ("POST", "/api/v1/visits/intake", {"patient_id": str(uuid.uuid4()), "text": "note"}),
        ("POST", f"/api/v1/documents/{uuid.uuid4()}/intake", None),
        ("GET", "/api/v1/auth/me", None),
    ],
)
def test_phi_routes_return_401_without_token(
    api: SimpleNamespace,
    method: str,
    path: str,
    json_body: dict | None,
) -> None:
    kwargs: dict = {}
    if json_body is not None:
        kwargs["json"] = json_body
    response = api.client.request(method, path, **kwargs)
    assert response.status_code == 401
    _assert_no_phi(response)


def test_stt_and_document_upload_return_401_without_token(api: SimpleNamespace) -> None:
    stt = api.client.post(
        "/api/v1/stt/transcribe",
        files={"file": ("clip.wav", b"xx", "audio/wav")},
    )
    assert stt.status_code == 401
    visits = api.client.post(
        "/api/v1/stt/visits",
        data={"patient_id": str(uuid.uuid4())},
        files={"file": ("clip.wav", b"xx", "audio/wav")},
    )
    assert visits.status_code == 401
    upload = api.client.post(
        "/api/v1/documents/upload",
        data={"patient_id": str(uuid.uuid4())},
        files={"file": ("note.txt", b"hello", "text/plain")},
    )
    assert upload.status_code == 401
    xray = api.client.post(
        f"/api/v1/xray/patients/{uuid.uuid4()}/analyze",
        params={"document_id": str(uuid.uuid4())},
        files={"file": ("ZaraNightingale-chest.png", b"xx", "image/png")},
    )
    assert xray.status_code == 401
    _assert_no_phi(xray)


def test_public_routes_remain_open(api: SimpleNamespace) -> None:
    assert api.client.get("/health").status_code == 200
    assert api.client.get("/").status_code == 200
    email = f"open-{uuid.uuid4().hex[:8]}@example.com"
    created = _register(api.client, email, "patient")
    assert created["email"] == email
    token_response = api.client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": PASSWORD},
    )
    assert token_response.status_code == 200


def test_invalid_bearer_token_returns_401(api: SimpleNamespace) -> None:
    response = api.client.get(
        "/api/v1/patients",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert response.status_code == 401
    _assert_no_phi(response)


def test_patient_cannot_read_another_patient_record(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient", name="Owner")
    _, stranger_headers = _auth_user(api, "patient", name="Stranger")
    doctor, doctor_headers = _auth_user(api, "doctor", name="Clinician")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)

    allowed = api.client.get(f"/api/v1/patients/{record['id']}", headers=owner_headers)
    assert allowed.status_code == 200
    assert allowed.json()["full_name"] == PHI_NAME

    denied = api.client.get(f"/api/v1/patients/{record['id']}", headers=stranger_headers)
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Not authorized"
    _assert_no_phi(denied)

    staff = api.client.get(f"/api/v1/patients/{record['id']}", headers=doctor_headers)
    assert staff.status_code == 200


def test_linked_user_can_read_patient_admin_sees_all(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    linked, linked_headers = _auth_user(api, "patient")
    admin, admin_headers = _auth_user(api, "admin")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)

    # Simulate a record link that has already passed the application's
    # approval workflow. Client-supplied linked_user_id is intentionally ignored.
    async def _approve_link_for_test() -> None:
        async with api.factory() as session:
            patient = await session.get(Patient, uuid.UUID(record["id"]))
            assert patient is not None
            patient.linked_user_id = uuid.UUID(linked["id"])
            await session.commit()

    asyncio.run(_approve_link_for_test())
    linked_get = api.client.get(f"/api/v1/patients/{record['id']}", headers=linked_headers)
    assert linked_get.status_code == 200
    listed = api.client.get("/api/v1/patients", headers=linked_headers)
    assert listed.status_code == 200
    assert any(row["id"] == record["id"] for row in listed.json())
    admin_list = api.client.get("/api/v1/patients", headers=admin_headers)
    assert any(row["id"] == record["id"] for row in admin_list.json())


def test_patient_create_uses_token_owner_not_client_user_id(api: SimpleNamespace) -> None:
    user, headers = _auth_user(api, "patient")
    other, _other_headers = _auth_user(api, "patient")
    response = api.client.post(
        "/api/v1/patients",
        headers=headers,
        json={
            "owner_user_id": other["id"],
            "full_name": "Self Record",
            "date_of_birth": "1992-01-01",
            "gender": "male",
        },
    )
    assert response.status_code == 201
    assert response.json()["owner_user_id"] == user["id"]
    assert response.json()["owner_user_id"] != other["id"]


def test_patient_list_is_scoped_and_not_audited(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    _, stranger_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    before = len(_audit_rows(api.factory))

    stranger_list = api.client.get("/api/v1/patients", headers=stranger_headers)
    assert stranger_list.status_code == 200
    assert stranger_list.json() == []

    owner_list = api.client.get("/api/v1/patients", headers=owner_headers)
    assert [row["id"] for row in owner_list.json()] == [record["id"]]

    after = _audit_rows(api.factory)
    assert len(after) == before


def test_single_patient_get_and_mutations_write_audit(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    _doctor, _doctor_headers = _auth_user(api, "doctor")
    _admin, admin_headers = _auth_user(api, "admin")
    record = _create_patient(api.client, owner_headers, owner["id"], "Pat")
    creates = [row for row in _audit_rows(api.factory) if row.action == "create"]
    assert len(creates) == 1
    assert creates[0].resource_type == "patient"
    assert str(creates[0].resource_id) == record["id"]

    got = api.client.get(f"/api/v1/patients/{record['id']}", headers=owner_headers)
    assert got.status_code == 200
    reads = [row for row in _audit_rows(api.factory) if row.action == "read"]
    assert len(reads) == 1

    updated = api.client.put(
        f"/api/v1/patients/{record['id']}",
        headers=admin_headers,
        json={"blood_group": "O+"},
    )
    assert updated.status_code == 200
    updates = [row for row in _audit_rows(api.factory) if row.action == "update"]
    assert len(updates) == 1

    deleted = api.client.delete(f"/api/v1/patients/{record['id']}", headers=admin_headers)
    assert deleted.status_code == 204
    deletes = [row for row in _audit_rows(api.factory) if row.action == "delete"]
    assert len(deletes) == 1
    assert asyncio.run(_get_patient(api.factory, uuid.UUID(record["id"]))) is None
    assert any(row.id == deletes[0].id for row in _audit_rows(api.factory))


def test_visit_intake_requires_scope_and_audits_create(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    _, stranger_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    _grant_ai_consent(api.factory, record["id"], owner["id"])
    payload = {
        "patient_id": record["id"],
        "text": "Visit date: 2026-03-15\nMedication: DrugX\n",
        "modality": "voice",
    }
    denied = api.client.post("/api/v1/visits/intake", json=payload, headers=stranger_headers)
    assert denied.status_code == 403
    _assert_no_phi(denied)

    created = api.client.post("/api/v1/visits/intake", json=payload, headers=doctor_headers)
    assert created.status_code == 201
    visit_id = created.json()["visit_id"]
    intake_audits = [
        row
        for row in _audit_rows(api.factory)
        if row.action == "create" and row.resource_type == "visit"
    ]
    assert len(intake_audits) == 1
    assert str(intake_audits[0].resource_id) == visit_id
    assert intake_audits[0].intake_modality in {"voice", "document"}

    listed = api.client.get("/api/v1/visits", headers=stranger_headers)
    assert listed.status_code == 200
    assert listed.json() == []


def test_document_upload_401_and_403_ignore_client_uploader(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    stranger, stranger_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    files = {"file": ("note.txt", b"lab note", "text/plain")}
    denied = api.client.post(
        "/api/v1/documents/upload",
        headers=stranger_headers,
        data={
            "patient_id": record["id"],
            "uploaded_by_user_id": stranger["id"],
            "document_type": "lab",
        },
        files=files,
    )
    assert denied.status_code == 403
    _assert_no_phi(denied)

    indexed = api.client.post(
        f"/api/v1/documents/patients/{record['id']}/index",
        headers=stranger_headers,
    )
    assert indexed.status_code == 403


def test_chat_rejects_client_user_id_and_out_of_scope(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    stranger, stranger_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    denied = api.client.post(
        f"/api/v1/chat/patients/{record['id']}",
        headers=stranger_headers,
        json={"question": "what meds", "user_id": stranger["id"]},
    )
    assert denied.status_code == 403
    _assert_no_phi(denied)
    me = api.client.get("/api/v1/auth/me", headers=owner_headers)
    assert me.status_code == 200
    assert me.json()["id"] == owner["id"]


def test_register_cannot_mint_staff_role(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    created = _register(api.client, f"attacker-{uuid.uuid4().hex[:8]}@example.com", "admin")
    assert created["role"] == "patient"
    headers = _login(api.client, created["email"])
    denied = api.client.get(f"/api/v1/patients/{record['id']}", headers=headers)
    assert denied.status_code == 403
    _assert_no_phi(denied)


def test_save_as_visit_transcript_matches_ocr_shape(api: SimpleNamespace) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)
    _grant_ai_consent(api.factory, record["id"], owner["id"])
    intake_text = (
        "Visit date: 2026-03-15\n"
        "Visit type: consultation\n"
        "Chief complaint: headache\n"
        "Diagnosis: ConditionY\n"
        "Medication: DrugX\n"
        "Allergy: AllergenZ\n"
    )
    ocr = api.client.post(
        "/api/v1/visits/intake",
        headers=doctor_headers,
        json={"patient_id": record["id"], "text": intake_text, "modality": "ocr"},
    )
    assert ocr.status_code == 201, ocr.text
    voice = api.client.post(
        "/api/v1/visits/intake",
        headers=doctor_headers,
        json={
            "patient_id": record["id"],
            "transcript": intake_text,
            "intake_modality": "voice",
        },
    )
    assert voice.status_code == 201, voice.text
    ocr_body = ocr.json()
    voice_body = voice.json()
    assert ocr_body["intake_modality"] == "document"
    assert voice_body["intake_modality"] == "voice"
    assert ocr_body["condition_count"] == voice_body["condition_count"] == 1
    assert ocr_body["medication_count"] == voice_body["medication_count"] == 1
    assert ocr_body["allergy_count"] == voice_body["allergy_count"] == 1
    _assert_no_phi(ocr)
    _assert_no_phi(voice)

    stranger, stranger_headers = _auth_user(api, "patient")
    denied = api.client.get(f"/api/v1/visits/{voice_body['visit_id']}", headers=stranger_headers)
    assert denied.status_code == 403
    _assert_no_phi(denied)


def test_rag_index_error_omits_exception_phi(api: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    owner, owner_headers = _auth_user(api, "patient")
    doctor, doctor_headers = _auth_user(api, "doctor")
    record = _create_patient(api.client, owner_headers, owner["id"], PHI_NAME)

    async def _insert_document() -> uuid.UUID:
        async with api.factory() as session:
            document = Document(
                patient_id=uuid.UUID(record["id"]),
                uploaded_by_user_id=uuid.UUID(doctor["id"]),
                document_type="lab",
                file_url="local://x",
                file_data=None,
                original_filename="note.txt",
                mime_type="text/plain",
                ocr_text="lab note",
            )
            session.add(document)
            await session.commit()
            await session.refresh(document)
            return document.id

    document_id = asyncio.run(_insert_document())

    async def boom(self, *, db, document_id):  # noqa: ARG001
        raise RuntimeError(f"chunk failed for {PHI_NAME}")

    monkeypatch.setattr(DocumentUploadService, "index_existing_document", boom)
    response = api.client.post(f"/api/v1/rag/index/{document_id}", headers=doctor_headers)
    assert response.status_code == 500
    assert "chunk failed" not in response.text
    _assert_no_phi(response)
