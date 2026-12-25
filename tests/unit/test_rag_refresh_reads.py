"""Deterministic read-count guard for the real RAG indexer refresh path.

The timed ``rag_refresh`` performance gate preloads corpus text and measures
chunking and indexing only. This test runs the real indexer on a fixed corpus
and counts content reads, so an extra read pass cannot slip past that gate.
"""

from __future__ import annotations

import pathlib

CORPUS = {
    f"doc-{index:03d}.md": (
        f"# Document {index}\n\n"
        + (
            f"## Section\n\nDocument {index} has fixed text for checking how often "
            "the RAG indexer reads content files. " * 6 + "\n\n"
        )
        * 3
    )
    for index in range(6)
}


def _run_indexer(monkeypatch, corpus: pathlib.Path, index_dir: pathlib.Path):
    import rag.indexing as indexing

    reads: list[str] = []
    original_read_text = pathlib.Path.read_text

    def counting_read_text(self, *args, **kwargs):
        path = pathlib.Path(self)
        if path.parent == corpus:
            reads.append(path.name)
        return original_read_text(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(pathlib.Path, "read_text", counting_read_text)
        retriever = indexing.initialize_knowledge_base(
            str(corpus),
            index_path=str(index_dir),
            embedding_provider="none",
        )
    return retriever, reads


def test_real_indexer_reads_each_new_or_changed_file_once(tmp_path, monkeypatch):
    import rag.indexing as indexing

    corpus = tmp_path / "kb"
    index_dir = tmp_path / "index"
    monkeypatch.setattr(indexing, "Chroma", None)
    corpus.mkdir()
    for name, text in CORPUS.items():
        (corpus / name).write_text(text, encoding="utf-8")

    try:
        indexing.clear_chunk_cache()
        retriever, cold_reads = _run_indexer(monkeypatch, corpus, index_dir)
        assert retriever is not None
        assert retriever.documents
        assert sorted(cold_reads) == sorted(CORPUS)

        retriever, warm_reads = _run_indexer(monkeypatch, corpus, index_dir)
        assert retriever is not None
        assert warm_reads == []

        changed = ["doc-001.md", "doc-004.md"]
        for name in changed:
            (corpus / name).write_text(
                CORPUS[name] + "\nThis paragraph changed the file.\n",
                encoding="utf-8",
            )

        retriever, changed_reads = _run_indexer(monkeypatch, corpus, index_dir)
        assert retriever is not None
        assert sorted(changed_reads) == changed
    finally:
        indexing.clear_chunk_cache()
