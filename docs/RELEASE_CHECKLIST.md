# Release Checklist

- [ ] All CI jobs green on `main` (lint, smoke, tests, audit, performance).
- [ ] `ruff check .` and `ruff format --check .` clean.
- [ ] `mypy` blocking scopes (`src/ui`, `src/config`) pass.
- [ ] PTY smoke tests pass (`tests/integration/test_prod_ui_pty_smoke.py`, `test_prod_ui_pty_menus.py`).
- [ ] Version bumped in `pyproject.toml`.
- [ ] `CHANGELOG.md` regenerated (`python scripts/generate_changelog.py`).
- [ ] Tag created (`git tag vX.Y.Z`) and pushed.
- [ ] CD workflow produces GitHub Release with checksums.
