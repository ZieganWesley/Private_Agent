"""Tests for issue #119: tools find the workspace and explain empty results."""

import pytest
from langchain_core.documents import Document

from agent.capabilities import available_capabilities, enable_capability
from sandbox import SandboxManager
from tools import get_tool_context
from tools.capabilities_tool import enable_capability as enable_capability_tool
from tools.filesystem import read_local_file
from tools.rag_tools import index_documents, search_documents
from tools.repository_intelligence import find_symbol_tool


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(SandboxManager, "root_dir", None)
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "util.py").write_text(
        "def greet():\n    return 'hi'\n", encoding="utf-8"
    )
    (root / "README.md").write_text("# Sample\n", encoding="utf-8")
    SandboxManager.set_root(str(root))
    return root


def test_find_symbol_defaults_to_the_workspace_root(workspace):
    result = find_symbol_tool.invoke({"name": "greet"})

    assert "function greet in src/util.py:1" in result


def test_find_symbol_missing_result_names_the_searched_folder(workspace):
    result = find_symbol_tool.invoke({"name": "absent"})

    assert "No symbol named 'absent' found in" in result
    assert str(workspace.resolve()) in result
    assert "root_path" in result


def test_unknown_capability_lists_the_available_packs():
    result = enable_capability("Bogus")

    assert result.startswith("Unknown capability: Bogus.")
    for name in available_capabilities():
        assert name in result


def test_enable_capability_tool_passes_the_pack_list_through():
    result = enable_capability_tool.invoke({"name": "Bogus"})

    assert "Available capabilities:" in result


def test_missing_document_index_explains_how_to_enable_rag():
    result = search_documents.invoke({"query": "anything"})

    assert "No document index" in result
    assert "--rag" in result


def test_read_file_suggests_a_close_workspace_name(workspace):
    result = read_local_file.invoke({"file_path": "README.mdz"})

    assert "not found" in result
    assert "Did you mean 'README.md'?" in result


def test_read_file_without_a_near_match_keeps_a_plain_error(workspace):
    result = read_local_file.invoke({"file_path": "nothing/here.txt"})

    assert result == "Error: File 'nothing/here.txt' not found."


class _KeywordStore:
    def __init__(self, documents):
        self.documents = documents

    def similarity_search(self, query, k=5, collection=None):
        return [doc for doc in self.documents if query in doc.page_content][:k]


def test_index_documents_makes_search_return_workspace_content(workspace, monkeypatch):
    captured = {}

    def fake_initialize(docs_path, *, index_path=None, **kwargs):
        captured["docs_path"] = docs_path
        captured["index_path"] = index_path
        return _KeywordStore(
            [
                Document(
                    page_content="greet returns a greeting",
                    metadata={"source": "README.md"},
                )
            ]
        )

    monkeypatch.setattr("rag.indexing.initialize_knowledge_base", fake_initialize)
    get_tool_context().vectorstore = None

    indexed = index_documents.invoke({"directory": "."})
    found = search_documents.invoke({"query": "greeting"})

    assert indexed.startswith("Indexed 1 chunk(s) from '.'")
    assert ".private_agent" in captured["index_path"]
    assert captured["docs_path"] == str(workspace.resolve())
    assert "greet returns a greeting" in found
    assert "README.md" in found


def test_index_documents_reports_a_folder_without_documents(workspace, monkeypatch):
    monkeypatch.setattr(
        "rag.indexing.initialize_knowledge_base",
        lambda *_args, **_kwargs: _KeywordStore([]),
    )

    result = index_documents.invoke({"directory": "."})

    assert "No supported documents were found" in result
