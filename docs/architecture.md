# Architecture

Private Agent is a local-first terminal agent. The CLI starts a session, the
runtime binds a provider and model, and each turn runs a bounded tool loop with
context compaction. All persistent state stays in local SQLite and RAG storage.

Implementation guidance: [../AGENTS.md](../AGENTS.md). Module ownership for the
terminal chrome: [ui-architecture.md](ui-architecture.md).

## Runtime flow

1. `src/cli.py` parses flags, resolves the configuration path and starts the
   session loop. `src/config/` reads the user's section-based
   `private_config.conf`, migrates a legacy `private_config.json`, and merges
   the project's JSON overrides.
2. `agent/runtime.py` prepares the session (`_prepare_session`,
   `_build_session_setup`) and binds the selected provider.
3. `agent/provider_selection.py` selects a local runtime (Ollama, LM Studio,
   llama.cpp) or an approved online endpoint and model, and filters embedding
   and reranker models out of the chat list.
4. `agent/session/session_orchestration.py` starts the chat surface through
   `ui/session_ui.start_session_surface`, passing the same `CommandCompleter`
   the line prompt uses.
5. `ui/chat_screen.py` owns the full-screen layout (ready header,
   conversation pane, input pane, status ribbon) and reads keys in cbreak mode
   inside the input pane.
6. `agent/turn_executor.py` runs each turn: builds context, invokes the model,
   executes authorized tools through the sandbox, and streams the answer.
7. `agent/command_dispatch.py` handles slash commands; `/mission`, `/steer`,
   `/pause`, `/resume` and `/stop` drive missions and turn control.
8. `database/` persists conversation history, episodic/learned memory, tasks,
   plans, skills and missions in SQLite; `rag/` keeps the local index.
9. On shutdown the runtime closes clients, tasks and temporary state and saves
   the session summary.

## Application flow at a glance

```text
cli.py
  └─ agent/runtime.py (session loop)
       ├─ agent/provider_selection.py  → local runtime / online endpoint
       ├─ agent/session/…              → session state, resume, stats
       │    └─ ui/session_ui.py        → ui/chat_screen.py (full screen)
       ├─ agent/turn_executor.py       → context → model → tools → stream
       │    ├─ agent/context/…          → context engine, compaction
       │    ├─ src/tools/…              → sandboxed tool calls
       │    └─ agent/command_dispatch.py → slash commands, missions
       ├─ database/…                   → SQLite memory and plans
       └─ rag/…                        → index, retrieve, rerank
```

## Module map

| Area | Modules | Responsibility |
|---|---|---|
| Entry point | `src/cli.py`, `src/config/` | Flags; section-based `.conf` loading, migration, project JSON merge and typed settings. |
| Orchestration | `src/agent/runtime.py` | Session loop, startup, tool authorization, shutdown. |
| Provider selection | `src/agent/provider_selection.py` | Local/online provider and model selection. |
| Turn execution | `src/agent/turn_executor.py`, `src/agent/session/session_run_turns.py`, `src/agent/session/turn_limits.py` | Context assembly, model calls, tool loop, and bounded tool rounds/calls. |
| Command dispatch | `src/agent/command_dispatch.py`, `src/agent/commands/` | Slash commands and maintenance actions. |
| Sessions | `src/agent/session/` | Chat surface startup, resume, state, stats, summaries, turn loop and turn limits. |
| Context | `src/agent/context/` | Context engine, manager, policy, profiles and cache. |
| Providers | `src/agent/providers/` | Provider clients, fallback, reporting and resume. |
| Models | `src/agent/model_catalog.py`, `src/agent/local_runtimes.py`, `src/agent/model_selection.py` | Model discovery, role classification, selection. |
| Permissions | `src/agent/permissions.py`, `src/agent/thinking_availability.py` | Permission modes and thinking capability gating. |
| Missions | `src/agent/missions.py`, `src/agent/turn_control.py`, `src/agent/task_orchestrator.py` | Mission loop, steering, pause/stop control, and typed step evidence. |
| Tools | `src/tools/` | Filesystem, network, web/media, memory, planning, RAG, MCP. |
| RAG | `src/rag/` | Chunking, indexing, retrieval, reranking, route selection. |
| Memory | `src/database/` | Conversation, episodic, learned, task, skill and mission state. |
| Sandbox | `src/sandbox/`, `src/code_tasks/` | Command isolation and coding workspaces. |
| UI | `src/ui/` | Console, theme, status bar, spinner, full-screen chat, completion. |
| Observability | `src/agent/agent_metrics.py`, `src/utils/run_logging.py` | Best-effort agent metrics and opt-in JSONL debug logs with redaction. |

`agent/__init__.py` is a compatibility facade that falls back to the helper
module that now owns each exported name.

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

CI (`.github/workflows/CI.yml`) runs lint, mypy (fully blocking for every
module in `[tool.mypy] files`, which covers all of `src`), smoke tests
with the import budget, the full
test suite,
security scans and the performance gate. CD (`.github/workflows/CD.yml`) derives
the next version from Conventional Commits, writes `CHANGELOG.md` and release
notes, builds and verifies distributions, publishes the GitHub Release, and
commits the version metadata. See [releasing.md](releasing.md).

## Recent Architectural Additions

- **Adaptive Power & Terminal Lifecycle (`src/ui/power_profile.py`, `src/ui/terminal_shell.py`)**: `AdaptivePowerManager` scales polling, stream repaint intervals, and worker caps across `performance`, `balanced`, and `powersave` tiers; `TerminalShell` owns the alternate-screen buffer and resets extended key/bracketed-paste modes on exit.
- **Section-Based Config & Migration (`src/config/__init__.py`)**: Default user configuration uses `~/.config/private_agent/private_config.conf` (`[section]` INI with inline `# type: ... | values: ...` comments) with automatic migration from legacy `private_config.json`.
- **MCP Inspection & Thread-Safe Connectors (`src/tools/mcp/mcp_tools.py`, `src/tools/mcp_connectors/__init__.py`)**: Added `validate_mcp_server_config()`, `inspect_configured_mcp_servers()`, `threading.Lock`-protected connector registry, and `ConfiguredMCPConnector` (sync config validation via `connect()`, async tool loading via `await aconnect()`).
- **P7 Turn-Loop Split (`src/agent/session/session_run_turns.py` and helpers)**: Prompting, retrieval, the tool loop, code-task handling and turn commands now live in `session_prompting.py`, `session_retrieval.py`, `session_turn_loop.py`, `session_code_task.py` and `session_turn_commands.py`; `session/turn_limits.py` resolves local caps and online consent.
- **Agent Metrics (`src/agent/agent_metrics.py`)**: Best-effort tool and turn events are recorded to the shared `AgentMetrics` table and exposed through `get_agent_metrics`.
