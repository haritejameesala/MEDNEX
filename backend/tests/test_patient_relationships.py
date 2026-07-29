import uuid
from datetime import date

from app.models import Patient, User


def test_patient_relationships_can_be_initialized_without_ambiguity():
    owner = User(
        id=uuid.uuid4(),
        email="owner@example.com",
        password_hash="hash",
        full_name="Owner User",
        role="doctor",
    )
    linked = User(
        id=uuid.uuid4(),
        email="linked@example.com",
        password_hash="hash",
        full_name="Linked User",
        role="patient",
    )

    patient = Patient(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        linked_user_id=linked.id,
        full_name="Test Patient",
        date_of_birth=date(1990, 1, 1),
        gender="male",
    )

    owner.patients.append(patient)
    linked.linked_patients.append(patient)

    assert owner.patients[0] is patient
    assert patient.owner_user is owner
    assert patient.linked_user is linked
