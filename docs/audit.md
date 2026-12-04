# Repository Audit

## Performance & Memory
- **High** The agent runtime was split into `agent/provider_selection.py`,
  `agent/turn_executor.py` and `agent/command_dispatch.py`, with session
  helpers under `agent/session/`; `agent/runtime.py` remains the orchestrator
  and stays within the module size guardrail.
- **High** Context history is hard-capped to `MAX_HISTORY_MESSAGES` and stored
  messages are truncated to `MAX_CONTEXT_TOKENS * 4` chars.
- **Medium** Heavy optional imports (RAG, media, skills, learning) are lazy, so
  the core import stays inside the 1.5 s CI budget
  (`scripts/check_import_budget.py`).
- **Medium** Repository indexing uses process-pool parsing for 8+ files
  (`src/repository_intelligence/indexer.py`).
- **Medium** Targeted performance benchmarks (startup import, RAG refresh,
  scroll render, completion, calculator/tool evaluation, sandbox path
  validation) run in CI and compare against `scripts/perf_baseline.json`
  (`scripts/perf_check.py --check`, weekly `.github/workflows/perf.yml`).
- **Low** Startup is still dominated by `langchain_core` and `ollama`; further
  gains require dependency-level work.

## Security
- **Medium** Shell execution requires explicit approval and runs through the
  sandbox (`src/tools/shell.py`).
- **Medium** Filesystem git inspection uses a bounded subprocess with timeout
  (`src/tools/filesystem.py`).
- **Medium** Downloads reject executable/script extensions and stay inside the
  workspace (`src/tools/web.py`).
- **Low** No path-traversal bypass found in the audited filesystem helpers;
  workspace boundaries are enforced.
- **Low** Secrets are not stored in the repository; configuration reads keys
  from environment variables (`api_key_env`, `auth_header_env`).
- **Low** Platform-specific package-manager mappings in
  `src/platform_support.py` derive from `/etc/os-release`; they remain
  distro-aware by design.

## UI / Accessibility
- **Medium** Accessible mode is supported via `PRIVATE_AGENT_ACCESSIBLE=1` and
  `NO_COLOR=1`.
- **Low** The live status bar provides real-time updates (`ui/status_bar.py`,
  `ui/ribbon.py`, `ui/state.py`).
- **Low** The developer-only UI self-check lives outside the shipped package:
  `python scripts/ui_check.py` (the `--ui-check` flag was removed).
- **Low** Disabled-command UX is locked by tests: thinking commands stay
  visible and struck through, Tab skips them, other disabled commands are
  omitted from suggestions.

## Code Quality
- **Low** Ruff lint and format checks pass.
- **Low** The full test suite passes: 1915 passed, 18 skipped, 0 failed.
- **Low** MyPy is blocking for `src/ui` and `src/config`; the wider `src`
  report stays informational until its lazy-import and sqlite typing issues are
  resolved.
- **Low** Module size guardrails are updated for the split runtime modules.
- **Low** The import budget gate fails on a near-doubling startup regression,
  using the median of five runs.

## Fixed During Audit
- Packaging: added `platform_support` to `py-modules`.
- Lazy imports and compatibility wrappers restored monkeypatch targets.
- Context compaction fallback and memory caps.
- Deep profiling coverage for RAG chunking, calculator AST evaluation, sandbox
  path validation and shell-risk evaluation.
- Reranker-only and embedding models are filtered from local chat model lists
  while remaining available for reranking and retrieval.

## Follow-ups
- Broaden blocking MyPy scope once lazy `__getattr__` typing is covered.
- Add structured debug events around tool execution and model selection.
- Keep review findings and suggested follow-ups in
  `docs/improvements.md`; there is no `known_issues.md`.
