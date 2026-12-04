# Architecture

Private Agent is a local-first terminal agent. The CLI starts a session, the
runtime binds a provider and model, and each turn runs a bounded tool loop with
context compaction. All persistent state stays in local SQLite and RAG storage.

See [AGENTS.md](../AGENTS.md) for implementation guidance.

## Runtime flow

1. `src/cli.py` parses flags and starts the session loop.
2. `agent/runtime.py` prepares the session (`_prepare_session`,
   `_build_session_setup`) and binds the selected provider.
3. `agent/provider_selection.py` selects a local runtime (Ollama, LM Studio,
   llama.cpp) or an approved online endpoint and model.
4. `agent/turn_executor.py` runs each turn: builds context, invokes the model,
   executes authorized tools, and streams the answer.
5. `agent/command_dispatch.py` handles slash commands; `agent/session/`
   orchestrates the chat surface, resume, state and summaries.
6. `ui/` renders the transcript, status ribbon, spinner and turn summaries;
   `ui/session_ui.py:start_session_surface` is called from
   `agent/session/session_orchestration.py` (via the turn executor) and owns
   all terminal chrome.
7. `database/` persists conversation history, episodic/learned memory, tasks,
   plans, skills and missions in SQLite.
8. On shutdown the runtime closes clients, tasks and temporary state.

## Module map

| Area | Modules | Responsibility |
|---|---|---|
| Entry point | `src/cli.py`, `src/config/` | Flags, configuration loading and validation. |
| Orchestration | `src/agent/runtime.py` | Session loop, startup, tool authorization, shutdown. |
| Provider selection | `src/agent/provider_selection.py` | Local/online provider and model selection. |
| Turn execution | `src/agent/turn_executor.py` | Context assembly, model calls, tool loop. |
| Command dispatch | `src/agent/command_dispatch.py`, `src/agent/commands/` | Slash commands and maintenance actions. |
| Sessions | `src/agent/session/` | Chat surface startup, resume, state, stats, summaries. |
| Context | `src/agent/context/` | Context engine, manager, policy, profiles and cache. |
| Providers | `src/agent/providers/` | Provider clients, fallback, reporting and resume. |
| Models | `src/agent/model_catalog.py`, `src/agent/local_runtimes.py`, `src/agent/model_selection.py` | Model discovery, role classification, selection. |
| Permissions | `src/agent/permissions.py`, `src/agent/thinking_availability.py` | Permission modes and thinking capability gating. |
| Tools | `src/tools/` | Filesystem, network, web/media, memory, planning, RAG, MCP. |
| RAG | `src/rag/` | Chunking, indexing, retrieval, reranking, route selection. |
| Memory | `src/database/` | Conversation, episodic, learned, task, skill and mission state. |
| Sandbox | `src/sandbox/`, `src/code_tasks/` | Command isolation and coding workspaces. |
| UI | `src/ui/` | Console, theme, status bar, spinner, transcript, completion. |
| Observability | `src/utils/run_logging.py` | Opt-in JSONL debug logs with redaction. |

## Boundaries

- UI output goes through `src/ui`; business modules do not print chrome.
- Permission decisions (tool permission, workspace access, network consent,
  local media approval) stay separate and are never bypassed.
- Heavy imports (RAG, media, skills, learning) stay lazy so startup remains
  within the import budget.
- In-memory context is bounded: history is capped, compaction triggered at the
  configured threshold, and stored messages truncated.
- Generated files, caches and clients are cleaned up deterministically.

## Delivery

CI (`.github/workflows/CI.yml`) runs lint, mypy (fully blocking for `src/ui`
and `src/config`), smoke tests with the import budget, the full test suite,
security scans and the performance gate. CD (`.github/workflows/CD.yml`) derives
the next version from Conventional Commits, writes `CHANGELOG.md` and release
notes, builds and verifies distributions, publishes the GitHub Release, and
commits the version metadata. See [RELEASING.md](RELEASING.md).
