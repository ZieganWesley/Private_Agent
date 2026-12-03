# Features

## Core
- Local-first chat with Ollama, LM Studio, and llama.cpp.
- Online providers with permission gating.
- Tool use with filesystem, network, media, memory, and planning tools.
- Context compaction and bounded history.
- Local RAG indexing and retrieval.
- Model discovery with role routing: embedding and reranker models are
  separated from chat models, and a reranker-only model stays available for
  retrieval reranking without appearing in the chat model list.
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
- `THINKING_OVERRIDE` (config `models.thinking_override`, or the `THINKING_OVERRIDE` global in `agent.runtime`) forces thinking slash commands (`/thinking`, `/think`, `/effort`, `/think-status`) to be available even when the active provider reports no thinking capability. When disabled for a provider, those commands are blocked and stay visible in the input pane's completion list, struck through and dimmed, while argument completion is suppressed and Tab skips them; help also strikes them through.
- See `agent/thinking_availability.py`.

## Release automation
- Conventional Commits drive the next version (major/minor/patch), the
  `CHANGELOG.md` section and the release notes.
- CD builds and verifies the distributions, publishes the `vX.Y.Z` GitHub
  Release with notes, an asset manifest and `SHA256SUMS.txt`, then commits the
  version metadata back to `main`.
- Manual dispatch and explicit `vX.Y.Z` tags are supported for hotfixes and
  retries. See `docs/RELEASING.md`.
- The release plan, changelog, and version bump can be reproduced locally
  with `scripts/release_plan.py`, `scripts/generate_changelog.py` and
  `scripts/bump_version.py`.

## Disabled commands UX
- A disabled command offers no argument completions and cannot be inserted with Tab.
- The thinking commands (`/thinking`, `/think`, `/effort`) stay visible in the input pane's completion list when disabled, rendered struck through and dimmed so users can see the capability exists but is unsupported; Tab skips over them without changing the typed text.
- All other disabled commands are excluded from slash suggestions, and help renders every disabled command struck through with the reason. `THINKING_OVERRIDE` can re-enable thinking commands.
- See `ui/completion.py` and `ui/chat_screen.py`.
