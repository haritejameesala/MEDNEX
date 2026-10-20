from __future__ import annotations

import re
from typing import List

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def chunk_text(text: str, chunk_size: int = 4, overlap: int = 1) -> list[str]:
    """Split text into overlapping sentence-aware chunks.

    The chunker preserves sentence boundaries by splitting the source text on
    sentence delimiters first, then grouping complete sentences into chunks.
    The overlap is expressed as a number of sentences so the same context is
    preserved between adjacent chunks.
    """

    if not text or not text.strip():
        return []

    sentences = [segment.strip() for segment in _SENTENCE_SPLIT_RE.split(text.strip()) if segment.strip()]
    if not sentences:
        return [text.strip()]

    normalized_chunk_size = max(1, int(chunk_size))
    normalized_overlap = max(0, min(normalized_chunk_size - 1, int(overlap)))

    chunks: list[str] = []
    start = 0
    while start < len(sentences):
        end = min(len(sentences), start + normalized_chunk_size)
        chunk = " ".join(sentences[start:end]).strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(sentences):
            break
        start += max(1, normalized_chunk_size - normalized_overlap)

    return chunks
