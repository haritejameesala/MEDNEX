from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.visits import list_visits


class _Scalars:
    def all(self):
        return []


class _Result:
    def scalars(self):
        return _Scalars()


class _FakeSession:
    def __init__(self, doctor):
        self.doctor = doctor
        self.statement = None

    async def scalar(self, statement):
        return self.doctor

    async def execute(self, statement):
        self.statement = statement
        return _Result()


@pytest.mark.asyncio
async def test_doctor_queue_is_limited_to_visits_assigned_to_that_doctor():
    hospital_id = uuid4()
    doctor_id = uuid4()
    user = SimpleNamespace(id=uuid4(), role="doctor", hospital_id=hospital_id)
    doctor = SimpleNamespace(id=doctor_id)
    db = _FakeSession(doctor)

    await list_visits(db=db, viewer=user)

    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "visits.doctor_id =" in sql
    assert str(doctor_id) in sql
    assert "visits.hospital_id =" in sql
