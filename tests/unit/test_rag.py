import json
import os
import pathlib
import sys
import types
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from rich.console import Console

from agent import (
    _build_bounded_user_input,
    _token_count,
    format_retrieved_citations,
    memory_context,
    trim_history_to_context_budget,
)
from database import PersistentMemory

try:
    from agent import get_robust_chat_model
except ImportError:
    # Fallback definition if not explicitly exposed in agent
    def get_robust_chat_model(primary_model_name, fallback_model_name, tools=None):
        from langchain_ollama import ChatOllama

        try:
            model = ChatOllama(model=primary_model_name)
            if tools:
                model = model.bind_tools(tools)
            return model
        except Exception:
            model = ChatOllama(model=fallback_model_name)
            if tools:
                model = model.bind_tools(tools)
            return model


from rag import (
    HybridRAGRetriever,
    initialize_knowledge_base,
)
from rag.indexing import (
    ChunkingSettings,
    _read_index_state,
    _split_into_chunks,
    _write_index_state_atomic,
)
from rag.retrieval import _tokenize

console = Console()


def test_context_budget_preserves_newest_messages():
    history = [
        HumanMessage(content="older " * 200),
        AIMessage(content="middle " * 80),
        HumanMessage(content="newest"),
    ]
    bounded = trim_history_to_context_budget(history, "question", 30)
    assert bounded == [history[-1]]


def test_prompt_tokenizer_fallback_is_traceable_without_prompt_content(monkeypatch):
    from agent import prompts

    events = []

    class BrokenTokenizer:
        def encode(self, _text):
            raise ValueError("failure contained private user input")

    monkeypatch.setattr(prompts, "_get_tokenizer", lambda: BrokenTokenizer())
    monkeypatch.setattr(
        prompts,
        "_TOKENIZER_FALLBACKS_REPORTED",
        set(),
    )
    monkeypatch.setattr(
        prompts,
        "log_event",
        lambda _logger, event, **fields: events.append((event, fields)),
    )

    assert prompts.token_count("private user input") == 4
    assert events == [
        (
            "prompt.tokenizer_fallback",
            {
                "level": prompts.logging.WARNING,
                "stage": "count",
                "error_type": "ValueError",
                "fallback": "character_estimate",
            },
        )
    ]
    assert "private user input" not in repr(events)


def test_context_budget_keeps_query_and_bounds_local_context():
    bounded = _build_bounded_user_input(
        "Local context",
        "past summary " * 10000,
        "source notes " * 10000,
        "answer this exact question",
        120,
    )
    assert "answer this exact question" in bounded
    assert _token_count(bounded) <= 120


def test_context_budget_includes_system_prompt_and_bounds_long_query():
    from langchain_core.messages import SystemMessage

    from agent.prompts import calculate_prompt_budgets

    system_prompts = [SystemMessage(content="rules " * 100)]
    budget, output_budget = calculate_prompt_budgets(
        system_prompts, context_window=2000, max_output_tokens=400
    )
    assert budget + output_budget + _token_count(system_prompts[0].content) < 2000

    bounded = _build_bounded_user_input(
        "Context", "", "", "long question " * 1000, budget=40
    )
    assert _token_count(bounded) <= 40


def test_retrieved_source_citations_are_independent_of_model_response():
    documents = [
        types.SimpleNamespace(
            metadata={"source": "/docs/guide.pdf", "page": 5, "chunk": 2}
        ),
        types.SimpleNamespace(
            metadata={"source": "/docs/guide.pdf", "page": 5, "chunk": 2}
        ),
        types.SimpleNamespace(metadata={"source": "/docs/readme.md", "chunk": 0}),
    ]
    assert format_retrieved_citations(documents) == [
        "/docs/guide.pdf (page 5) (chunk 2)",
        "/docs/readme.md (chunk 0)",
    ]


def test_rag_chunker_splits_long_documents_with_overlap():
    chunks = _split_into_chunks(
        "x" * 2500,
        ChunkingSettings(strategy="fixed", chunk_size=1200, chunk_overlap=200),
    )
    assert len(chunks) == 3
    assert all(chunks)


def test_reset_knowledge_base_removes_only_configured_index(tmp_path):
    from rag import reset_knowledge_base

    index = tmp_path / "chroma"
    index.mkdir()
    (index / "index.bin").write_bytes(b"data")
    sibling = tmp_path / "keep.txt"
    sibling.write_text("keep", encoding="utf-8")

    assert pathlib.Path(reset_knowledge_base(str(index))) == index
    assert not index.exists()
    assert sibling.read_text(encoding="utf-8") == "keep"


def test_reset_knowledge_base_refuses_symlinks_and_protected_paths(tmp_path):
    from rag import reset_knowledge_base

    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "index-link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic-link"):
        reset_knowledge_base(str(link))
    with pytest.raises(ValueError, match="protected"):
        reset_knowledge_base(str(pathlib.Path.cwd()))
    assert target.is_dir()


@pytest.mark.asyncio
async def test_local_data_reset_requires_typed_confirmation(monkeypatch, tmp_path):
    import agent.runtime as agent

    index = tmp_path / "chroma"
    index.mkdir()
    memory = PersistentMemory(db_path=str(tmp_path / "memory.sqlite"))
    memory.save_message("session", "human", "private")
    memory.save_summary("session", "private summary")
    monkeypatch.setattr(memory_context, "RAG_INDEX_PATH", str(index))
    monkeypatch.setattr(agent.sys, "stdin", MagicMock(isatty=lambda: True))
    answers = iter(["3", "no"])

    async def ask(_prompt):
        return next(answers)

    await memory_context._offer_local_data_reset(memory, ask)

    assert index.is_dir()
    assert memory.load_history("session")[0].content == "private"
    assert memory.get_all_episodic_summaries(session_id="session") == [
        "private summary"
    ]
    memory.close()


@pytest.mark.asyncio
async def test_local_data_reset_clears_both_stores_after_confirmation(
    monkeypatch, tmp_path
):
    import agent.runtime as agent

    index = tmp_path / "chroma"
    index.mkdir()
    memory = PersistentMemory(db_path=str(tmp_path / "memory.sqlite"))
    memory.save_message("session", "human", "private")
    memory.save_summary("session", "private summary")
    monkeypatch.setattr(memory_context, "RAG_INDEX_PATH", str(index))
    monkeypatch.setattr(agent.sys, "stdin", MagicMock(isatty=lambda: True))
    answers = iter(["3", "RESET"])

    async def ask(_prompt):
        return next(answers)

    await memory_context._offer_local_data_reset(memory, ask)

    assert not index.exists()
    assert memory.load_history("session") == []
    assert memory.get_all_episodic_summaries(session_id="session") == []
    memory.close()


@patch("providers.adapters.OpenAICompatibleAdapter.embeddings")
@patch("rag.indexing.Chroma")
def test_rag_initialization_mocked(mock_chroma_class, mock_embeddings_class, tmp_path):
    doc_dir = tmp_path / "docs"
    doc_dir.mkdir()
    (doc_dir / "notes.txt").write_text(
        "Private agent vector search test content.", encoding="utf-8"
    )

    mock_vectorstore = MagicMock()
    mock_chroma_class.from_documents.return_value = mock_vectorstore

    vs = initialize_knowledge_base(str(doc_dir))
    assert vs is not None


def test_rag_initialization_with_invalid_or_empty_paths():
    """Ensure initialize_knowledge_base returns None immediately for empty, None, or invalid paths."""
    assert initialize_knowledge_base(None) is None
    assert initialize_knowledge_base("") is None
    assert initialize_knowledge_base("  ") is None
    assert initialize_knowledge_base("/nonexistent/directory/path/12345") is None


@patch(
    "providers.adapters.OpenAICompatibleAdapter.embeddings",
    side_effect=Exception("Connection refused"),
)
def test_rag_embedding_failure_fallback(mock_embeddings_class):
    vs = initialize_knowledge_base("/dummy/path")
    assert vs is None


def test_rag_corrupt_index_state_fails_closed_before_embedding(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    index = tmp_path / "index"
    index.mkdir()
    state_path = index / ".index_state.json"
    state_path.write_text("{broken", encoding="utf-8")
    with patch("providers.adapters.OpenAICompatibleAdapter.embeddings") as embeddings:
        assert initialize_knowledge_base(str(docs), index_path=str(index)) is None
    embeddings.assert_not_called()
    assert state_path.read_text(encoding="utf-8") == "{broken"


def test_rag_guided_recovery_preserves_corrupt_index(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("rebuild this index", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / ".index_state.json").write_text("{bad", encoding="utf-8")
    (index / "chroma.sqlite3").write_text("preserve", encoding="utf-8")
    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    vectorstore = MagicMock()
    monkeypatch.setattr("rag.indexing.Chroma", MagicMock())
    monkeypatch.setattr(
        "rag.indexing.Chroma.from_documents",
        MagicMock(return_value=vectorstore),
    )

    retriever = initialize_knowledge_base(
        str(docs),
        index_path=str(index),
        confirm_rebuild=lambda detail: "unreadable" in detail,
    )
    assert retriever is not None
    backups = list(tmp_path.glob("index.backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "chroma.sqlite3").read_text(encoding="utf-8") == "preserve"
    assert _read_index_state(index / ".index_state.json")


def test_rag_limits_file_size_and_keeps_state_write_atomic(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "large.txt").write_text("this is larger than allowed", encoding="utf-8")
    index = tmp_path / "index"
    monkeypatch.setattr("rag.indexing.RAG_MAX_FILE_BYTES", 4)

    class EmptyVectorStore:
        def __init__(self, **kwargs):
            pass

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr("rag.indexing.Chroma", EmptyVectorStore)
    retriever = initialize_knowledge_base(str(docs), index_path=str(index))
    assert retriever is not None
    assert _read_index_state(index / ".index_state.json") == {}

    state_path = index / ".index_state.json"
    original_state = '{"unchanged": {"mtime_ns": 1, "size": 1}}'
    state_path.write_text(original_state, encoding="utf-8")
    with (
        patch("rag.indexing.os.replace", side_effect=OSError("disk error")),
        pytest.raises(OSError, match="disk error"),
    ):
        _write_index_state_atomic(state_path, {"new": {"mtime_ns": 2, "size": 2}})
    assert state_path.read_text(encoding="utf-8") == original_state
    assert list(index.glob("*.tmp")) == []
    assert list(index.glob(".*.tmp")) == []


def test_rag_vector_failure_does_not_advance_index_state(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "changed.txt"
    source.write_text("updated document content", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").touch()
    state_path = index / ".index_state.json"
    old_state = {str(source.resolve()): {"mtime_ns": 1, "size": 1}}
    state_path.write_text(json.dumps(old_state), encoding="utf-8")

    class FailingVectorStore:
        def __init__(self, **kwargs):
            pass

        def get(self, where):
            return {"ids": []}

        def add_documents(self, documents, ids):
            raise RuntimeError("embedding write failed")

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr("rag.indexing.Chroma", FailingVectorStore)
    assert initialize_knowledge_base(str(docs), index_path=str(index)) is None
    assert _read_index_state(state_path) == old_state


def test_rag_modified_and_removed_sources_update_vector_store_and_state(
    tmp_path, monkeypatch
):
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    modified_source = docs / "modified.txt"
    modified_source.write_text("new shorter text", encoding="utf-8")
    removed_source = str((docs / "removed.txt").resolve())
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").touch()
    old_state = {
        str(modified_source.resolve()): {"mtime_ns": 1, "size": 100},
        removed_source: {"mtime_ns": 1, "size": 20},
    }
    state_path = index / ".index_state.json"
    state_path.write_text(json.dumps(old_state), encoding="utf-8")

    class ExistingVectorStore:
        def __init__(self, **kwargs):
            self.deleted = []
            self.added = []

        def get(self, where):
            assert where == {"source": str(modified_source.resolve())}
            return {"ids": ["obsolete-chunk"]}

        def add_documents(self, documents, ids):
            self.added.extend(ids)

        def delete(self, *, ids=None, where=None):
            self.deleted.append({"ids": ids, "where": where})

    store = ExistingVectorStore()
    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr(indexing, "Chroma", lambda **kwargs: store)

    retriever = initialize_knowledge_base(str(docs), index_path=str(index))

    assert retriever is not None
    assert len(store.added) == 1
    assert store.deleted == [
        {"ids": ["obsolete-chunk"], "where": None},
        {"ids": None, "where": {"source": removed_source}},
    ]
    assert set(_read_index_state(state_path)) == {str(modified_source.resolve())}


def test_rag_corrupt_vector_database_fails_closed_without_advancing_state(
    tmp_path, monkeypatch
):
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "notes.txt"
    source.write_text("source remains indexed", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").write_text("corrupt", encoding="utf-8")
    state_path = index / ".index_state.json"
    old_state = {str(source.resolve()): {"mtime_ns": 1, "size": 1}}
    state_path.write_text(json.dumps(old_state), encoding="utf-8")

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )

    def corrupt_vector_store(**kwargs):
        raise RuntimeError("database is corrupt")

    monkeypatch.setattr(indexing, "Chroma", corrupt_vector_store)

    assert initialize_knowledge_base(str(docs), index_path=str(index)) is None
    assert _read_index_state(state_path) == old_state
    assert (index / "chroma.sqlite3").read_text(encoding="utf-8") == "corrupt"


def test_rag_corrupt_vector_database_can_be_explicitly_preserved_and_rebuilt(
    tmp_path, monkeypatch
):
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "notes.txt"
    source.write_text("rebuild from this source", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    corrupt_file = index / "chroma.sqlite3"
    corrupt_file.write_text("corrupt bytes", encoding="utf-8")
    old_state = {str(source.resolve()): {"mtime_ns": 1, "size": 1}}
    (index / ".index_state.json").write_text(json.dumps(old_state), encoding="utf-8")
    vectorstore = MagicMock()
    chroma_calls = []

    class RecoveringChroma:
        def __new__(cls, **kwargs):
            chroma_calls.append("open")
            raise RuntimeError("vector database corruption")

        @classmethod
        def from_documents(cls, documents, embeddings, **kwargs):
            chroma_calls.append("rebuild")
            assert len(documents) == 1
            return vectorstore

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr(indexing, "Chroma", RecoveringChroma)

    retriever = initialize_knowledge_base(
        str(docs),
        index_path=str(index),
        confirm_rebuild=lambda detail: "vector database corruption" in detail,
    )

    backups = list(tmp_path.glob("index.backup-*"))
    assert retriever is not None
    assert chroma_calls == ["open", "rebuild"]
    assert len(backups) == 1
    assert (backups[0] / "chroma.sqlite3").read_text(
        encoding="utf-8"
    ) == "corrupt bytes"
    recorded = _read_index_state(index / ".index_state.json")
    for fingerprint in recorded.values():
        assert fingerprint.pop("chunking")
        assert fingerprint.pop("embedding") == indexing.embedding_signature()
    assert recorded == {
        str(source.resolve()): {
            "mtime_ns": source.stat().st_mtime_ns,
            "size": source.stat().st_size,
        }
    }


def test_rag_partial_vector_update_requires_confirmation_then_rebuilds(
    tmp_path, monkeypatch
):
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "changed.txt"
    source.write_text("new source content", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").write_text("previous state", encoding="utf-8")
    old_state = {str(source.resolve()): {"mtime_ns": 1, "size": 1}}
    state_path = index / ".index_state.json"
    state_path.write_text(json.dumps(old_state), encoding="utf-8")

    class PartiallyFailingStore:
        def __init__(self, **kwargs):
            self.index_path = pathlib.Path(kwargs["persist_directory"])

        def get(self, where):
            return {"ids": ["old-chunk"]}

        def add_documents(self, documents, ids):
            (self.index_path / "partial-update").write_text(
                ",".join(ids), encoding="utf-8"
            )

        def delete(self, **kwargs):
            raise RuntimeError("delete failed after vector upsert")

    rebuilt = MagicMock()

    class RecoveringChroma:
        def __new__(cls, **kwargs):
            return PartiallyFailingStore(**kwargs)

        @classmethod
        def from_documents(cls, documents, embeddings, **kwargs):
            assert len(documents) == 1
            return rebuilt

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr(indexing, "Chroma", RecoveringChroma)

    refused = initialize_knowledge_base(
        str(docs), index_path=str(index), confirm_rebuild=lambda _detail: False
    )
    assert refused is None
    assert _read_index_state(state_path) == old_state
    assert (index / "partial-update").exists()

    confirmed = initialize_knowledge_base(
        str(docs), index_path=str(index), confirm_rebuild=lambda _detail: True
    )
    backups = list(tmp_path.glob("index.backup-*"))
    assert confirmed is not None
    assert len(backups) == 1
    assert (backups[0] / "chroma.sqlite3").read_text(
        encoding="utf-8"
    ) == "previous state"
    assert (backups[0] / "partial-update").exists()
    assert not (index / "partial-update").exists()
    assert set(_read_index_state(state_path)) == {str(source.resolve())}


def test_rag_enforces_corpus_byte_limit(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    first = docs / "a.txt"
    second = docs / "b.txt"
    first.write_text("abc", encoding="utf-8")
    second.write_text("def", encoding="utf-8")
    index = tmp_path / "index"
    monkeypatch.setattr("rag.indexing.RAG_MAX_FILE_BYTES", 10)
    monkeypatch.setattr("rag.indexing.RAG_MAX_CORPUS_BYTES", 4)

    class RecordingVectorStore:
        @classmethod
        def from_documents(cls, documents, embeddings, **kwargs):
            cls.sources = {doc.metadata["source"] for doc in documents}
            return cls()

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr("rag.indexing.Chroma", RecordingVectorStore)
    assert initialize_knowledge_base(str(docs), index_path=str(index)) is not None
    assert RecordingVectorStore.sources == {str(first.resolve())}
    assert set(_read_index_state(index / ".index_state.json")) == {str(first.resolve())}


def test_rag_enforces_pdf_page_and_document_chunk_limits(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "too-many-pages.pdf").write_bytes(b"pdf")
    (docs / "too-many-chunks.md").write_text("x" * 2400, encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").touch()
    monkeypatch.setattr("rag.indexing.RAG_MAX_PDF_PAGES", 1)
    monkeypatch.setattr("rag.indexing.RAG_MAX_DOCUMENTS", 1)
    pdf_module = types.ModuleType("pypdf")
    pdf_module.PdfReader = lambda path: types.SimpleNamespace(
        pages=[object(), object()]
    )
    monkeypatch.setitem(sys.modules, "pypdf", pdf_module)

    class EmptyVectorStore:
        def __init__(self, **kwargs):
            pass

        def get(self, where):
            return {"ids": []}

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr("rag.indexing.Chroma", EmptyVectorStore)
    assert initialize_knowledge_base(str(docs), index_path=str(index)) is not None
    assert _read_index_state(index / ".index_state.json") == {}


def _hybrid_document(index):
    return types.SimpleNamespace(
        page_content=f"document {index}",
        metadata={"source": f"source-{index}", "chunk": index},
    )


def test_hybrid_rag_selects_top_bm25_candidates_without_full_sort():
    class FakeBM25:
        def get_scores(self, query):
            assert query == ["query"]
            return [0.4, 0.9, 0.9, 0.2, 0.7]

    documents = [_hybrid_document(index) for index in range(5)]
    retriever = HybridRAGRetriever.__new__(HybridRAGRetriever)
    retriever.documents = documents
    retriever.bm25 = FakeBM25()
    retriever.vectorstore = MagicMock()
    retriever.vectorstore.similarity_search.return_value = []

    results = retriever.similarity_search("query", k=2)

    assert results == [documents[1], documents[2]]


def test_hybrid_rag_rrf_rewards_documents_ranked_by_both_backends():
    documents = [_hybrid_document(index) for index in range(3)]

    class FakeBM25:
        def get_scores(self, query):
            return [0.5, 0.9, 0.7]

    retriever = HybridRAGRetriever.__new__(HybridRAGRetriever)
    retriever.documents = documents
    retriever.bm25 = FakeBM25()
    retriever.vectorstore = MagicMock()
    retriever.vectorstore.similarity_search.return_value = documents

    results = retriever.similarity_search("query", k=3)

    assert results == [documents[1], documents[0], documents[2]]
    assert len({id(document) for document in results}) == 3


def test_hybrid_rag_tokenizer_lowercases_and_strips_punctuation():
    assert _tokenize("Error, ERROR! state-of-the-art don't v1.2") == [
        "error",
        "error",
        "state-of-the-art",
        "don't",
        "v1.2",
    ]


def test_hybrid_rag_falls_back_when_documents_have_no_tokens():
    vectorstore = MagicMock()
    vectorstore.similarity_search.return_value = [
        types.SimpleNamespace(page_content="!!!", metadata={"source": "noise"})
    ]

    retriever = HybridRAGRetriever(
        vectorstore,
        [types.SimpleNamespace(page_content="!!!", metadata={"source": "noise"})],
    )

    assert retriever.bm25 is None
    assert retriever.similarity_search("???", k=4) == [
        vectorstore.similarity_search.return_value[0]
    ]


def _capture_indexing(monkeypatch):
    captured = []

    class RecordingStore:
        @classmethod
        def from_documents(cls, docs, embeddings, **kwargs):
            captured.extend(docs)
            return MagicMock()

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr("rag.indexing.Chroma", RecordingStore)
    return captured


def test_rag_follows_symlinks_and_indexes_hardlinks_once(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "linked.txt").write_text("outside symlink content", encoding="utf-8")
    (outside / "tree").mkdir()
    (outside / "tree" / "deep.md").write_text("deep linked content", encoding="utf-8")
    (docs / "file_link.txt").symlink_to(outside / "linked.txt")
    (docs / "dir_link").symlink_to(outside / "tree", target_is_directory=True)
    (docs / "loop").symlink_to(docs, target_is_directory=True)
    (docs / "real.txt").write_text("real content", encoding="utf-8")
    os.link(docs / "real.txt", docs / "hard.txt")
    captured = _capture_indexing(monkeypatch)

    assert (
        initialize_knowledge_base(str(docs), index_path=str(tmp_path / "index"))
        is not None
    )

    texts = sorted(doc.page_content for doc in captured)
    assert texts == [
        "deep linked content",
        "outside symlink content",
        "real content",
    ]


def test_rag_indexes_sqlite_databases_read_only(tmp_path, monkeypatch):
    import sqlite3

    docs = tmp_path / "docs"
    docs.mkdir()
    db_path = docs / "people.sqlite"
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE people (name TEXT, note TEXT, data BLOB)")
    connection.execute("INSERT INTO people VALUES ('Ada', 'mathematician', x'00ff')")
    connection.commit()
    connection.close()
    (docs / "fake.db").write_text("not a database", encoding="utf-8")
    captured = _capture_indexing(monkeypatch)

    assert (
        initialize_knowledge_base(str(docs), index_path=str(tmp_path / "index"))
        is not None
    )

    assert len(captured) == 1
    content = captured[0].page_content
    assert "SQLite table people" in content
    assert "name=Ada" in content and "note=mathematician" in content
    assert "<blob 2 bytes>" in content


def test_knowledge_base_signature_changes_with_new_or_updated_files(tmp_path):
    from rag import knowledge_base_signature

    docs = tmp_path / "docs"
    docs.mkdir()
    first = docs / "a.txt"
    first.write_text("one", encoding="utf-8")
    baseline = knowledge_base_signature(str(docs))
    assert knowledge_base_signature(str(docs)) == baseline

    (docs / "b.md").write_text("two", encoding="utf-8")
    after_add = knowledge_base_signature(str(docs))
    assert after_add != baseline

    first.write_text("one changed", encoding="utf-8")
    assert knowledge_base_signature(str(docs)) != after_add
    assert knowledge_base_signature(str(tmp_path / "missing")) is None


def test_tokenizer_uses_bundled_vocabulary_without_network(monkeypatch, tmp_path):
    import tiktoken.load

    from agent import prompts

    def no_network(*_args, **_kwargs):
        raise AssertionError("Tokenizer vocabulary must not be downloaded.")

    monkeypatch.setattr(tiktoken.load, "read_file", no_network)
    monkeypatch.delenv("TIKTOKEN_CACHE_DIR", raising=False)
    monkeypatch.setenv("DATA_GYM_CACHE_DIR", str(tmp_path / "empty-cache"))
    prompts._get_tokenizer.cache_clear()
    try:
        encoding = prompts._get_tokenizer()
        assert encoding is not None
        assert encoding.encode("hello world") == [15339, 1917]
    finally:
        prompts._get_tokenizer.cache_clear()


def test_tokenizer_fallback_warns_visibly(monkeypatch, capsys):
    from agent import prompts

    monkeypatch.setattr(prompts, "_TOKENIZER_FALLBACKS_REPORTED", set())
    monkeypatch.setattr(prompts, "log_event", lambda *_a, **_k: None)

    prompts._report_tokenizer_fallback("load", OSError("offline"))

    assert "Tokenizer warning" in capsys.readouterr().err


def test_initialize_knowledge_base_creates_missing_folder(tmp_path):
    from rag import indexing

    missing = tmp_path / "does_not_exist" / "rag"
    assert not missing.exists()
    indexing.initialize_knowledge_base(str(missing))
    assert missing.is_dir()


def test_embedding_signature_records_provider_model_and_endpoint(monkeypatch):
    from rag import indexing

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "auto")
    monkeypatch.setattr(indexing, "EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setattr(indexing, "EMBEDDING_BASE_URL", "http://127.0.0.1:11434/v1")
    assert (
        indexing.embedding_signature() == "nomic-embed-text@http://127.0.0.1:11434/v1"
    )

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "none")
    assert indexing.embedding_signature() == "none"

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "auto")
    monkeypatch.setattr(indexing, "EMBEDDING_MODEL", "text-embedding-bge")
    monkeypatch.setattr(indexing, "EMBEDDING_BASE_URL", "http://127.0.0.1:1234/v1/")
    assert (
        indexing.embedding_signature() == "text-embedding-bge@http://127.0.0.1:1234/v1"
    )


def test_changing_the_embedder_rebuilds_the_whole_index(tmp_path, monkeypatch, capsys):
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "notes.txt"
    source.write_text("embedding rebuild source", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    (index / "chroma.sqlite3").touch()
    state_path = index / ".index_state.json"
    state_path.write_text(
        json.dumps(
            {
                str(source.resolve()): {
                    "mtime_ns": source.stat().st_mtime_ns,
                    "size": source.stat().st_size,
                    "chunking": "default",
                    "embedding": "ollama:previous-embedder",
                }
            }
        ),
        encoding="utf-8",
    )
    added = []

    class ExistingVectorStore:
        def __init__(self, **kwargs):
            pass

        def get(self, where):
            return {"ids": ["old-chunk"]}

        def add_documents(self, documents, ids):
            added.extend(ids)

        def delete(self, *, ids=None, where=None):
            return None

    monkeypatch.setattr(
        "providers.adapters.OpenAICompatibleAdapter.embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr(indexing, "Chroma", lambda **kwargs: ExistingVectorStore())

    retriever = initialize_knowledge_base(str(docs), index_path=str(index))

    assert retriever is not None
    assert len(added) == 1
    assert "embedding provider or model changed" in capsys.readouterr().out
    recorded = indexing._read_index_state(state_path)
    assert {fingerprint["embedding"] for fingerprint in recorded.values()} == {
        indexing.embedding_signature()
    }


def test_embeddings_can_come_from_an_openai_compatible_adapter(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from providers import adapters
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("lm studio only machine", encoding="utf-8")
    index = tmp_path / "index"
    seen = {}

    def fake_embeddings(self, model, *, base_url):
        seen["model"] = model
        seen["base_url"] = base_url
        return object()

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "openai-compatible")
    monkeypatch.setattr(indexing, "EMBEDDING_BASE_URL", "http://127.0.0.1:1234/v1")
    monkeypatch.setattr(adapters.OpenAICompatibleAdapter, "embeddings", fake_embeddings)
    monkeypatch.setattr(
        indexing,
        "Chroma",
        SimpleNamespace(
            from_documents=lambda documents, embeddings, **kwargs: MagicMock(),
        ),
    )

    retriever = initialize_knowledge_base(str(docs), index_path=str(index))

    assert retriever is not None
    assert seen["base_url"] == "http://127.0.0.1:1234/v1"
    assert seen["model"] == indexing.EMBEDDING_MODEL


def test_missing_openai_compatible_embedding_client_fails_closed(tmp_path, monkeypatch):
    pytest.importorskip(
        "langchain_chroma",
        reason="requires the optional 'rag' extra (langchain-chroma); "
        "install with pip install -e '.[rag]'",
    )
    from providers import adapters
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("no embeddings here", encoding="utf-8")

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "openai-compatible")
    monkeypatch.setattr(
        adapters.OpenAICompatibleAdapter,
        "embeddings",
        lambda self, model, *, base_url: None,
    )

    assert (
        initialize_knowledge_base(str(docs), index_path=str(tmp_path / "index-missing"))
        is None
    )


def test_remote_embedding_endpoint_warns_before_sending_chunks(
    tmp_path, monkeypatch, capsys
):
    from types import SimpleNamespace

    from providers import adapters
    from rag import indexing

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.txt").write_text("remote embeddings", encoding="utf-8")

    monkeypatch.setattr(indexing, "EMBEDDING_PROVIDER", "openai-compatible")
    monkeypatch.setattr(indexing, "EMBEDDING_BASE_URL", "http://10.0.0.5:11434/v1")
    monkeypatch.setattr(
        adapters.OpenAICompatibleAdapter,
        "embeddings",
        lambda self, model, *, base_url: object(),
    )
    monkeypatch.setattr(
        indexing,
        "Chroma",
        SimpleNamespace(
            from_documents=lambda documents, embeddings, **kwargs: MagicMock()
        ),
    )

    initialize_knowledge_base(str(docs), index_path=str(tmp_path / "index-remote"))

    assert "is not on this machine" in capsys.readouterr().out


def test_initialize_knowledge_base_works_without_chroma_extra(monkeypatch, tmp_path):
    import sys

    monkeypatch.setitem(sys.modules, "langchain_chroma", None)
    import rag.indexing as _indexing

    monkeypatch.setattr(_indexing, "Chroma", None, raising=False)
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "a.txt").write_text("hello world", encoding="utf-8")
    (kb / "b.txt").write_text("foo bar", encoding="utf-8")
    (kb / "c.txt").write_text("hello again", encoding="utf-8")

    from rag import initialize_knowledge_base

    retriever = initialize_knowledge_base(str(kb))
    assert retriever is not None
    assert getattr(retriever, "vectorstore", None) is None
    assert getattr(retriever, "keyword_backend", None) in {"bm25", "fts5"}
    results = retriever.similarity_search("hello", k=2)
    assert results
    assert "hello" in results[0].page_content


def test_hybrid_retriever_uses_fts5_when_rank_bm25_missing(monkeypatch):
    import sys

    from langchain_core.documents import Document

    from rag.retrieval import HybridRAGRetriever, _Fts5KeywordIndex

    monkeypatch.setitem(sys.modules, "rank_bm25", None)
    documents = [
        Document(
            page_content=f"chunk {index} topic{index}",
            metadata={"source": f"d{index}.md"},
        )
        for index in range(5)
    ]
    retriever = HybridRAGRetriever(None, documents)
    if _Fts5KeywordIndex.available():
        assert retriever.keyword_backend == "fts5"
    else:
        assert retriever.keyword_backend is None
