# Release Checklist

See [RELEASING.md](RELEASING.md) for the full automated, manual/hotfix and
failure-recovery procedures.

- [ ] Merged change follows Conventional Commits and includes `(#PR)` where possible.
- [ ] All CI jobs green on `main` (lint, smoke, tests, audit, performance).
- [ ] `ruff check .` and `ruff format --check .` clean.
- [ ] `mypy` blocking scopes (`src/ui`, `src/config`) pass.
- [ ] Import budget passes (`python scripts/check_import_budget.py`).
- [ ] PTY smoke tests pass (`tests/integration/test_prod_ui_pty_smoke.py`, `test_prod_ui_pty_menus.py`, `test_prod_ui_pty_live_input.py`).
- [ ] Performance gate passes (`python scripts/perf_check.py --check`), and the weekly `.github/workflows/perf.yml` run is green.
- [ ] Deep profiling baseline is current (`python scripts/regenerate_deep_profiling_baseline.py --check`).
- [ ] Docs are current: release notes/checklist, `docs/TESTING.md`, and `docs/AUDIT.md` counts.
- [ ] `python scripts/release_plan.py --dry-run` shows the expected version, bump and grouped notes.
- [ ] CD builds and verifies the built CLI, then publishes the `vX.Y.Z` GitHub Release with notes and checksums.
- [ ] CD commits `pyproject.toml` and `CHANGELOG.md` back to `main` with `[skip ci]`.

Manual/hotfix: dispatch CD from `main`, or push an explicit `vX.Y.Z` tag after
the fix is on `main`. Recovery: re-run CD for the same commit. If the release was
published but the metadata commit failed, re-run CD for the release tag: the
planner reports `Bump: recovery`, rewrites the missing `pyproject.toml` version
and `CHANGELOG.md` section, and CD commits them; if it refuses with "older than
the latest release tag", fix the requested version or the history first.
