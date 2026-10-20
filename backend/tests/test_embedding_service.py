from app.ai.embeddings.service import chunk_text


def test_chunk_text_splits_into_reasonable_segments() -> None:
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron"
    chunks = chunk_text(text, chunk_size=10, overlap=2)
    assert len(chunks) > 1
    assert all(isinstance(chunk, str) and chunk for chunk in chunks)
