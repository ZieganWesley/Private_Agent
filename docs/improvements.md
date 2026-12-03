# Suggested Improvements

## Developer view
- Broaden blocking MyPy scope from `src/ui` and `src/config` to the rest of
  `src` once lazy `__getattr__` imports and sqlite row typing are covered.
- Extend deep profiling to more sandbox and code-task paths, keeping the
  deterministic metrics in `tests/unit/deep_profiling_baseline.json`.
- Add structured debug events around tool execution and model selection without
  logging secrets or full prompts.
- Keep release automation covered by focused tests as the changelog grouping and
  recovery paths evolve (`tests/unit/test_release_plan.py`).
- Add a lightweight import-time regression for optional RAG/media extras.

## End-user view
- Keep command help and slash commands consistent and discoverable, including
  the struck-through disabled-command states.
- Surface clear loading, empty, and error states in the terminal UI.
- Preserve fast incremental rendering for long chats, and keep the status
  ribbon accurate in both footer modes.
- Show model roles (chat, embedding, rerank) clearly during local runtime
  selection so reranker-only models are not mistaken for chat models.
