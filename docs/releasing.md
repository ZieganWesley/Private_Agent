# Releasing private-agent

Releases are automated from Conventional Commits. The project version in
`pyproject.toml` is the source of truth; release tags are `vMAJOR.MINOR.PATCH`.
Legacy `build-<sha>-<run>` tags are ignored by the planner.

## Commit and tag conventions

- `feat: ...` and `feat(scope): ...` → minor release.
- `fix:`, `perf:`, `refactor:`, `docs:`, `test:`, `build:`, `ci:`, `chore:`,
  and `style:` → patch release.
- `feat!:`, `fix(scope)!:`, or a `BREAKING CHANGE: ...` footer → major release.
- Non-conventional commits still appear under “Other Changes” and cause a patch
  release.
- Include the PR number as `(#123)` in the subject when squash-merging. Merge
  commits named `Merge pull request #123 from ...` are listed under “Merged Pull
  Requests” automatically.

## Normal automated release

1. Merge a pull request into `main` through the normal CI path.
2. The successful CI run triggers `CD.yml`.
3. `scripts/release_plan.py` finds the latest release tag, reads the commits
   since that tag, derives the semver bump, writes the next version into
   `pyproject.toml`, prepends `CHANGELOG.md`, and writes release notes to
   `dist/RELEASE_NOTES.md`. Each generated bullet carries the commit body as an
   indented note, so a release says what changed and why. The subject alone
   stays the headline. Commit trailers (`Co-authored-by`, `Signed-off-by` and
   their peers) and tool footers are left out, because they record who took
   part, not what the release does. A blank line separates the notes from the
   `# Release Assets` table.
4. CD builds the wheel and source distribution, generates an asset manifest
   (embedded in the release notes) and a checksum list of the final files,
   verifies the CLI, publishes the GitHub Release and its `vX.Y.Z` tag, then
   commits the version and changelog back to `main` as
   `chore(release): vX.Y.Z [skip ci]`. The release notes are the curated
   `docs/release-notes/vX.Y.Z.md` when present, so document the user-visible
   changes there before triggering CD.

Re-running the release step for the same version does not add a second
changelog section: an existing `## vX.Y.Z` heading is left as it is.

To give a release hand-written, detailed notes, commit
`docs/release-notes/vX.Y.Z.md` with a Markdown heading. The planner uses that
file verbatim for both `CHANGELOG.md` and the GitHub release notes instead of
generating a commit list; the normal generated notes remain the fallback when
the file is absent.

A maintainer only needs to merge the change or trigger the workflow. The
`[skip ci]` release commit prevents a release loop, and CD also refuses to run
for a commit whose message starts with `chore(release):`.

CD checks out the exact commit CI validated (`workflow_run.head_sha`) and
tags that built commit, so a push to `main` in between two runs cannot make
the release point at an unvalidated commit. Two runs for the same branch are
serialized by a concurrency group, and a run with no changes writes no
version or changelog at all. A git history error (for example missing tags
from a shallow checkout) fails the run instead of being read as “no
changes”.

## Pre-release checklist

- [ ] Merged change follows Conventional Commits and includes `(#PR)` where possible.
- [ ] All CI jobs green on `main` (lint, smoke, tests, audit, performance).
- [ ] `ruff check .` and `ruff format --check .` clean.
- [ ] `mypy` (blocking over all of `src`) passes.
- [ ] Import budget passes (`python scripts/check_import_budget.py`).
- [ ] PTY smoke tests pass (`tests/integration/test_prod_ui_pty_smoke.py`,
      `test_prod_ui_pty_menus.py`, `test_prod_ui_pty_live_input.py`).
- [ ] Performance gate passes (`python scripts/perf_check.py --check`), and the
      weekly `.github/workflows/perf.yml` run is green.
- [ ] Deep profiling baseline is current
      (`python scripts/regenerate_deep_profiling_baseline.py --check`).
- [ ] Docs are current across `docs/`, including `configuration.md`,
      `testing.md`, `performance.md`, `audit.md` and this page; run the
      documentation link/format check if one is configured.
- [ ] `python scripts/release_plan.py --dry-run` shows the expected version,
      bump and grouped notes.
- [ ] CD builds and verifies the built CLI, then publishes the `vX.Y.Z` GitHub
      Release with notes and checksums.
- [ ] CD commits `pyproject.toml` and `CHANGELOG.md` back to `main` with
      `[skip ci]`.

## Local release tooling

| Script | Purpose |
|---|---|
| `scripts/release_plan.py` | Derive the next version, bump level and grouped notes; `--write` also updates `pyproject.toml` and `CHANGELOG.md`; `--dry-run` prints without writing. |
| `scripts/generate_changelog.py` | Regenerate the next `CHANGELOG.md` section from history (writes the file in place; run it on a scratch copy to preview). |
| `scripts/bump_version.py` | Bump the `pyproject.toml` version directly (`--part patch\|minor\|major`, `--dry-run`). |

The weekly (scheduled) and on-demand performance gate lives in
`.github/workflows/perf.yml` and runs `scripts/perf_check.py`; the release
workflow itself only runs the checks recorded in the checklist above.

## Manual or hotfix release

Use this when the automated workflow must be retried or a release must be made
without waiting for CI.

1. Dispatch **CD** from `main`:

   ```bash
   gh workflow run CD.yml --ref main
   ```

   If the workflow is unavailable, run the same steps locally from a clean
   checkout:

   ```bash
   python scripts/release_plan.py --dry-run
   python scripts/release_plan.py --write --notes-file dist/RELEASE_NOTES.md
   uv build
   ```

2. To create a hotfix release with an explicit version, push a version tag after
   the fix is on `main`:

   ```bash
   git tag v1.2.4
   git push origin v1.2.4
   ```

   CD accepts a pushed `v*.*.*` tag, uses that exact version, generates notes
   from the previous release tag, and records the version/changelog metadata.

3. If a version needs to bypass automatic inference during a manual run:

   ```bash
   python scripts/release_plan.py --release-version 1.2.4 --dry-run
   ```

## Recovery after a failed run

The workflow creates the GitHub Release before committing version metadata. If a
step fails, no tag or release is overwritten; re-run the workflow for the same
commit first.

- **Failure before the release is published:** fix the workflow or data, then
  dispatch CD again from `main`. The same version is derived because
  `pyproject.toml` has not been committed with the bump.
- **Release exists but the metadata commit failed:** the release tag is at
  `HEAD` while `pyproject.toml` still has the previous version. Re-run CD for
  that release tag: the planner detects the recorded version lagging the tag
  (`Bump: recovery`), rewrites the missing `pyproject.toml` version and
  `CHANGELOG.md` section, and CD leaves the existing release in place and
  commits that metadata. A rerun after the metadata is recorded reports no
  changes. If the planner refuses a version because it is older than the
  latest tag, it prints `release version ... is older than the latest release
  tag ...` and exits non-zero.

  As a last resort, push the missing commit manually:

  ```bash
  git add pyproject.toml CHANGELOG.md
  git commit -m "chore(release): v1.2.3 [skip ci]"
  git push origin HEAD:main
  ```

- **A tag exists without a release:** re-run CD with that tag, or create the
  release manually with the notes file already generated by the failed run:

  ```bash
  gh release create v1.2.3 dist/* \
    --title "private-agent v1.2.3" \
    --notes-file dist/RELEASE_NOTES.md
  ```

- **A bad release must be withdrawn:** delete the GitHub Release and its tag,
  restore the previous version in `pyproject.toml` and `CHANGELOG.md`, then push
  the correction. Do not reuse a published version for different contents.

## Binary assets

CD builds a standalone executable for each supported platform in the `binary`
job and attaches it to the release next to the wheel and the source archive.

| Asset | Runner |
|---|---|
| `private-agent-vX.Y.Z-linux-x86_64` | `ubuntu-latest` |
| `private-agent-vX.Y.Z-linux-arm64` | `ubuntu-24.04-arm` |
| `private-agent-vX.Y.Z-macos-x86_64` | `macos-15-intel` |
| `private-agent-vX.Y.Z-macos-arm64` | `macos-15` |

Windows is not built: the application refuses native Windows and points users
at WSL. The release job waits for the binary job (`needs: binary`), downloads
the executables into `dist/`, and the existing checksum and manifest steps then
cover them, so `SHA256SUMS.txt` and `RELEASE_ASSETS.md` list the binaries too.

Each binary is smoke tested before upload: the job runs it with `--help` inside
the 2.4 GB memory cap. The build uses PyInstaller in one-file mode and bundles
the source packages plus `src/resources`, so the target machine needs no Python.
Optional extras (`.[all]`) are not bundled; local model support needs a running
server on the machine. The binary cannot load packages installed in host
Python, so missing optional libraries point users to the Python 3.14 install.

To reproduce a binary locally:

```bash
python -m pip install pyinstaller==6.22.3
python scripts/build_binary.py --name private-agent-vX.Y.Z-linux-x86_64
./dist/private-agent-vX.Y.Z-linux-x86_64 --help
```

## Local verification

Run these before merging release automation changes:

```bash
python -m pytest -q tests/unit/test_release_plan.py
python scripts/release_plan.py --dry-run
python scripts/bump_version.py --part patch --dry-run
python scripts/build_binary.py --dry-run
actionlint .github/workflows/CD.yml
```

`generate_changelog.py` writes `CHANGELOG.md`, so preview it on a scratch
copy rather than in a working tree you plan to keep clean.

The planner's `--dry-run` prints the next version, bump level and grouped notes
without writing files. Use `--from-ref` and `--to-ref` to test a fixed commit
range.
