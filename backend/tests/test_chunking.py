from app.core.chunking import chunk_text


def test_sentence_chunking_preserves_boundaries_and_overlap() -> None:
    text = (
        "Alpha sentence ends here. Beta sentence follows. "
        "Gamma sentence continues. Delta sentence closes the paragraph."
    )

    chunks = chunk_text(text, chunk_size=2, overlap=1)

    assert len(chunks) == 3
    assert chunks[0].startswith("Alpha sentence")
    assert chunks[0].endswith("Beta sentence follows.")
    assert chunks[1].startswith("Beta sentence follows.")
    assert chunks[1].endswith("Gamma sentence continues.")
    assert chunks[2].startswith("Gamma sentence continues.")
    assert chunks[2].endswith("Delta sentence closes the paragraph.")
