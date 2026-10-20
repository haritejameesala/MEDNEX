import asyncio
import uuid
from types import SimpleNamespace

from app.ai.chat.service import ChatService


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, rows):
        self._rows = rows
        self.added = []
        self.commits = 0

    async def execute(self, *_args, **_kwargs):
        return FakeResult(self._rows)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        return None


def test_index_patient_documents_persists_chunks_and_embeddings(monkeypatch):
    service = ChatService()
    patient_id = uuid.uuid4()
    document = SimpleNamespace(
        id=uuid.uuid4(),
        patient_id=patient_id,
        visit_id=None,
        ocr_text="Patient history. Medication summary.",
        original_filename="report.pdf",
        document_type="report",
    )
    db = FakeSession([document])

    monkeypatch.setattr(
        "app.ai.chat.service.EmbeddingService.embed_documents",
        lambda texts: [[0.1, 0.2, 0.3] for _ in texts],
    )

    result = asyncio.run(service.index_patient_documents(db=db, patient_id=patient_id))

    assert result["indexed_documents"] == 1
    assert result["indexed_chunks"] == 2
    assert len(db.added) >= 2
    assert db.commits >= 1
