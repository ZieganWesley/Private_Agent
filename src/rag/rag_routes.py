"""Select and remember the RAG embedding and reranker models."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from providers.selection import (
    load_embedding_choice,
    load_reranker_choice,
    save_embedding_choice,
    save_reranker_choice,
)
from rag.embedding_resolver import ModelRoute, embedding_routes, rerank_routes


def _default_index(routes: tuple[ModelRoute, ...], remembered: dict | None) -> int:
    if remembered:
        model = str(remembered.get("model") or "")
        base_url = str(remembered.get("base_url") or "").rstrip("/")
        for index, route in enumerate(routes):
            if route.model == model and route.base_url.rstrip("/") == base_url:
                return index
    return 0


def choose_route(
    routes: tuple[ModelRoute, ...],
    *,
    role: str,
    console: Any,
    interactive: bool,
    remembered: dict | None = None,
) -> ModelRoute | None:
    """Return the only route, a remembered one, or the user's menu choice."""
    if not routes:
        return None
    if len(routes) == 1:
        return routes[0]

    default = _default_index(routes, remembered)
    if not interactive:
        return routes[default]

    title = f"{role.capitalize()} model"
    from ui.menu import select_menu

    answer = select_menu(
        title,
        [
            (str(index), f"{route.label} · {route.model}")
            for index, route in enumerate(routes, 1)
        ],
        console=console,
        default=str(default + 1),
        prompt=f"Select {role} model",
        subtitle=f"Multiple {role} models are available",
    )
    if answer is None:
        return routes[default]
    try:
        return routes[int(answer) - 1]
    except IndexError, TypeError, ValueError:
        return routes[default]


def runtime_for_online_selection(selection: dict | None) -> Any | None:
    """Describe the selected online endpoint as a RAG discovery runtime."""
    if not selection:
        return None
    embedding = tuple(selection.get("embedding_models") or ())
    rerank = tuple(selection.get("rerank_models") or ())
    if not embedding and not rerank:
        return None
    return SimpleNamespace(
        name="online endpoint",
        kind="openai-compatible",
        base_url=str(selection.get("base_url") or ""),
        embedding_models=embedding,
        records=tuple(
            SimpleNamespace(model_id=model, role="reranker") for model in rerank
        ),
    )


def resolve_rag_routes(
    *,
    runtimes: Any,
    registry: Any,
    console: Any,
    interactive: bool,
    embedding_enabled: bool = True,
    input_fn: Any = None,
    rag_requested: bool = True,
) -> tuple[ModelRoute | None, ModelRoute | None]:
    """Select both RAG routes, disabling the ones nobody serves.

    RAG is only active when BOTH an embedding model and a reranker are
    available from the endpoint used for this session.  Embedding and
    reranker models are never forced at the application level: when an
    endpoint does not serve one of them the user is asked (interactively)
    whether to fall back to an on-device (local) model instead.  A missing
    model disables semantic search gracefully rather than failing.
    """
    ask = input_fn if input_fn is not None else getattr(console, "input", None)

    embedding_routes_list = embedding_routes(runtimes, registry)
    rerank_routes_list = rerank_routes(runtimes, registry)

    # On-device fallback confirmation when the session endpoint lacks a model.
    # The local cosine reranker (``rag.rerank.rerank_with_fallback``) and the
    # local embedding path are used only when the user confirms, never forced.
    # Only ask when a local runtime is actually available to serve an on-device
    # model; otherwise the capability is silently disabled.
    use_ondevice_embedding = False
    if not embedding_routes_list and interactive and ask is not None and rag_requested:
        try:
            answer = (
                str(
                    ask(
                        "[warning][RAG][/warning] No embedding model from the configured "
                        "endpoint. Use an on-device/local embedding model instead? [y/N]: "
                    )
                )
                .strip()
                .lower()
            )
        except Exception:  # noqa: BLE001 - prompt failures disable the capability
            answer = ""
        use_ondevice_embedding = answer in {"y", "yes"}

    use_ondevice_rerank = False
    if not rerank_routes_list and interactive and ask is not None and rag_requested:
        try:
            answer = (
                str(
                    ask(
                        "[warning][RAG][/warning] No reranking model from the configured "
                        "endpoint. Use an on-device (local cosine) reranker instead? [y/N]: "
                    )
                )
                .strip()
                .lower()
            )
        except Exception:  # noqa: BLE001 - prompt failures disable the capability
            answer = ""
        use_ondevice_rerank = answer in {"y", "yes"}

    # ``choose_*`` always runs so the selection (including "disabled") is
    # remembered; an empty route list resolves to ``None`` and records "none".
    embedding = choose_embedding_route(
        embedding_routes_list if embedding_enabled else (),
        console=console,
        interactive=interactive,
    )
    rerank = choose_rerank_route(
        rerank_routes_list,
        console=console,
        interactive=interactive,
    )

    if embedding is None:
        console.print(
            "[warning][RAG][/warning] No embedding model is served by a "
            "configured endpoint; semantic search is disabled."
            + (
                " (on-device embedding requested but unavailable)"
                if use_ondevice_embedding
                else ""
            )
        )
    if rerank is None:
        console.print(
            "[warning][RAG][/warning] No reranking model is served by a "
            "configured endpoint; reranking falls back to the on-device cosine "
            "order."
            if use_ondevice_rerank
            else "[warning][RAG][/warning] No reranking model is served by a "
            "configured endpoint; reranking is disabled."
        )

    # RAG requires BOTH an embedding and a reranker to be active.  The reranker
    # may be the confirmed on-device cosine fallback.
    if embedding is None or (rerank is None and not use_ondevice_rerank):
        console.print(
            "[warning][RAG][/warning] RAG disabled: both an embedding model and a "
            "reranking model are required from the session endpoint."
        )
    return embedding, rerank


def _route_from_choice(role: str, choice: dict | None) -> ModelRoute | None:
    if not choice:
        return None
    provider = str(choice.get("provider") or "")
    if provider == "none":
        return None
    return ModelRoute(
        role,
        provider,
        str(choice.get("model") or ""),
        str(choice.get("base_url") or ""),
    )


def remembered_embedding_route() -> ModelRoute | None:
    """Return the embedding route remembered for this user, if any."""
    return _route_from_choice("embedding", load_embedding_choice())


def remembered_rerank_route() -> ModelRoute | None:
    """Return the reranker route remembered for this user, if any."""
    return _route_from_choice("rerank", load_reranker_choice())


def choose_embedding_route(
    routes: tuple[ModelRoute, ...],
    *,
    console: Any,
    interactive: bool,
) -> ModelRoute | None:
    """Select and remember the embedding route, disabling it when absent."""
    route = choose_route(
        routes,
        role="embedding",
        console=console,
        interactive=interactive,
        remembered=load_embedding_choice(),
    )
    if route is not None:
        save_embedding_choice(
            provider=route.label,
            model=route.model,
            base_url=route.base_url,
        )
    else:
        # Remember that this session found no embedding model so a later
        # reindex does not silently fall back to a configured default.
        save_embedding_choice(provider="none", model="disabled", base_url="")
    return route


def choose_rerank_route(
    routes: tuple[ModelRoute, ...],
    *,
    console: Any,
    interactive: bool,
) -> ModelRoute | None:
    """Select and remember the reranker, disabling reranking when absent."""
    route = choose_route(
        routes,
        role="reranker",
        console=console,
        interactive=interactive,
        remembered=load_reranker_choice(),
    )
    if route is not None:
        save_reranker_choice(
            label=route.label, model=route.model, base_url=route.base_url
        )
    else:
        save_reranker_choice(label="none", model="disabled", base_url="")
    return route




def preselect_multiple_rag_routes(
    *,
    runtimes: Any,
    registry: Any,
    console: Any,
    interactive: bool,
    embedding_enabled: bool = True,
) -> tuple[ModelRoute | None, ModelRoute | None] | None:
    """Prompt for embedding and reranker routes before the config summary
    whenever multiple models are present for either role.

    Returns ``(embedding_route, rerank_route)`` when both roles are already
    resolved without needing post-confirmation fallback prompts; otherwise
    returns ``None`` after saving any single/selected route for display.
    """
    emb_list = embedding_routes(runtimes, registry)
    rerank_list = rerank_routes(runtimes, registry)

    if len(emb_list) <= 1 and len(rerank_list) <= 1:
        if len(emb_list) == 1 and embedding_enabled:
            choose_embedding_route(emb_list, console=console, interactive=False)
        if len(rerank_list) == 1:
            choose_rerank_route(rerank_list, console=console, interactive=False)
        return None

    embedding = (
        choose_embedding_route(
            emb_list if embedding_enabled else (),
            console=console,
            interactive=interactive,
        )
        if emb_list
        else None
    )
    rerank = (
        choose_rerank_route(
            rerank_list,
            console=console,
            interactive=interactive,
        )
        if rerank_list
        else None
    )
    if (embedding is not None or not embedding_enabled) and rerank is not None:
        return embedding, rerank
    return None


__all__ = [
    "choose_embedding_route",
    "preselect_multiple_rag_routes",
    "choose_rerank_route",
    "choose_route",
    "remembered_embedding_route",
    "remembered_rerank_route",
    "resolve_rag_routes",
    "runtime_for_online_selection",
]
