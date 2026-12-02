# Features

## Core
- Local-first chat with Ollama, LM Studio, and llama.cpp.
- Online providers with permission gating.
- Tool use with filesystem, network, media, memory, and planning tools.
- Context compaction and bounded history.
- Local RAG indexing and retrieval.
- Skills and slash commands.
- Persistent memory and session summaries.
- Permission modes and sandboxed execution.
- Coding workspace isolation and test running.

## UI
- Rich terminal UI with live status bar.
- Accessible mode via `PRIVATE_AGENT_ACCESSIBLE=1`.
- NO_COLOR support.
- Context gauge and turn summaries.
- UI-only check trigger (`python scripts/ui_check.py`).

## Security
- Workspace boundary enforcement.
- Permission modes: auto, prompt, allowlist.
- Network permission persistence.
- Sandbox command isolation.

## Testing
- Unit and integration tests under `tests/`.
- UI accessibility and boundary tests.
- Sandbox and provider tests.

## Media Download Tool
- Model-callable tool to search for media content and download a selected result into the sandboxed workspace (commonly `downloads/`).
- Registered aliases include `download_media`, `search_and_download_media`, and related names.
- Supports direct URLs and search-result URL extraction; returns concise status and saved file path.
- Tests: `tests/unit/test_media_download.py`.

## Thinking override
- `THINKING_OVERRIDE` (config `models.thinking_override`, or the `THINKING_OVERRIDE` global in `agent.runtime`) forces thinking slash commands (`/thinking`, `/think`, `/effort`, `/think-status`) to be available even when the active provider reports no thinking capability. When disabled for a provider, those commands are blocked and shown as disabled (strikethrough) in completion.
- See `agent/thinking_availability.py`.

## Disabled commands UX
- Commands in the disabled set are excluded from slash suggestions and rendered with strikethrough in help/completion; Tab skips disabled entries. `THINKING_OVERRIDE` can re-enable thinking commands.
- See `ui/completion.py`.
