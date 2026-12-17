"""Document search and indexing tools for the agent."""

from langchain_core.tools import tool

from sandbox import SandboxManager

from . import get_tool_context


@tool
def search_documents(query: str, k: int = 5, collection: str | None = None) -> str:
    """Search the indexed local documents (RAG) for relevant passages.

    When ``collection`` is given, only chunks from that collection are returned.
    """
    context = get_tool_context()
    vectorstore = getattr(context, "vectorstore", None)
    if vectorstore is None:
        return (
            "No document index is available for this session. Run "
            "index_documents on a workspace folder, or start the agent with "
            "--rag <documents folder>, then search again."
        )
    try:
        results = vectorstore.similarity_search(query, k=k, collection=collection)
    except (ValueError, RuntimeError, OSError, TypeError) as exc:
        return f"Document search failed: {exc}"
    if not results:
        return "No relevant documents found."
    lines = []
    for index, doc in enumerate(results, 1):
        source = getattr(doc, "metadata", {}).get("source", "unknown")
        coll = getattr(doc, "metadata", {}).get("collection")
        label = f"{coll}: {source}" if coll else source
        content = getattr(doc, "page_content", "") or ""
        lines.append(f"[{index}] {label}\n{content}")
    return "\n\n".join(lines)


_RAG_UNAVAILABLE_MESSAGE = (
    "Local RAG indexing is optional. Install RAG support with "
    "`python -m pip install -e '.[rag]'`."
)


@tool
def index_documents(directory: str = ".") -> str:
    """Index documents from a workspace folder so search_documents can find them."""
    try:
        target = SandboxManager.validate_path(directory)
    except (ValueError, OSError) as exc:
        return f"Error: {exc}"
    if not target.is_dir():
        return f"Error: '{directory}' is not a workspace directory."
    try:
        from rag.indexing import initialize_knowledge_base

        store = initialize_knowledge_base(
            str(target),
            index_path=str(target / ".private_agent" / "document_index"),
        )
    except ImportError:
        from utils.optional_dependencies import import_optional_library

        if (
            import_optional_library("langchain_chroma", command="index_documents")
            is None
        ):
            return _RAG_UNAVAILABLE_MESSAGE
        from rag.indexing import initialize_knowledge_base

        store = initialize_knowledge_base(
            str(target),
            index_path=str(target / ".private_agent" / "document_index"),
        )
    chunks = list(getattr(store, "documents", []) or [])
    if not chunks:
        return (
            f"No supported documents were found in '{directory}'. Add .md, .txt, "
            ".pdf, .docx, .csv or .sqlite files and try again."
        )
    get_tool_context().vectorstore = store
    return (
        f"Indexed {len(chunks)} chunk(s) from '{directory}' for document search. "
        "Use search_documents to query them."
    )
