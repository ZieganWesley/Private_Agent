"""Tests for Conventional Commit release planning."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.bump_version import read_version
from scripts.release_plan import (
    Commit,
    _body_details,
    _release_notes_override,
    build_plan,
    collect_commits,
    collect_merged_prs,
    determine_bump,
    parse_commit,
    render_changelog,
    update_changelog,
)
from scripts.release_plan import (
    main as plan_main,
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()


def _commit(root: Path, subject: str, body: str = "") -> None:
    (root / "file.txt").write_text(subject, encoding="utf-8")
    _git(root, "add", "file.txt")
    message = f"{subject}\n\n{body}" if body else subject
    _git(root, "commit", "-m", message)


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.name", "Release Test")
    _git(tmp_path, "config", "user.email", "release@example.test")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    _commit(tmp_path, "chore: initial release")
    _git(tmp_path, "tag", "v1.0.0")
    _commit(tmp_path, "feat(ui): add release notes (#12)")
    _commit(
        tmp_path,
        "fix!: remove legacy provider API",
        "BREAKING CHANGE: legacy provider arguments were removed.",
    )
    _commit(tmp_path, "random maintenance update")
    _git(tmp_path, "checkout", "-b", "feature")
    _commit(tmp_path, "feat(api): add merged feature (#42)")
    _git(tmp_path, "checkout", "main")
    _git(
        tmp_path,
        "merge",
        "--no-ff",
        "feature",
        "-m",
        "Merge pull request #42 from example/feature",
    )
    return tmp_path


def test_plan_derives_major_version_and_grouped_notes(tmp_path):
    root = _repo(tmp_path)
    plan = build_plan(cwd=root)

    assert plan.previous_tag == "v1.0.0"
    assert plan.bump == "major"
    assert plan.next_version == "2.0.0"
    assert plan.has_changes is True
    assert "## Breaking Changes" in plan.notes
    assert "remove legacy provider API" in plan.notes
    assert "legacy provider arguments were removed" in plan.notes
    assert "## Features" in plan.notes
    assert "add release notes (#12)" in plan.notes
    assert "## Merged Pull Requests" in plan.notes
    assert "#42" in plan.notes
    assert "random maintenance update" in plan.notes


def test_non_conventional_commit_still_gets_notes_and_patch_bump(tmp_path):
    root = _repo(tmp_path)
    _git(root, "reset", "--hard", "v1.0.0")
    _commit(root, "Random maintenance update")

    plan = build_plan(cwd=root)

    assert plan.bump == "patch"
    assert plan.next_version == "1.0.1"
    assert "## Other Changes" in plan.notes
    assert "Random maintenance update" in plan.notes


def test_recovers_missing_metadata_for_an_existing_release(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    # A GitHub Release was published for the current main head, but the
    # metadata commit that records it never landed.
    _git(root, "tag", "v2.0.0")

    plan = build_plan(cwd=root)

    assert plan.bump == "recovery"
    assert plan.next_version == "2.0.0"
    assert plan.previous_tag == "v1.0.0"
    assert plan.has_changes is True
    assert "add release notes (#12)" in plan.notes
    assert "initial release" not in plan.notes

    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "argv", ["release_plan.py", "--write"])

    assert plan_main() == 0

    assert read_version(root / "pyproject.toml") == "2.0.0"
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.count("## v2.0.0 - ") == 1
    assert "## Features" in changelog


def test_recovery_is_idempotent_once_the_metadata_is_recorded(tmp_path):
    root = _repo(tmp_path)
    _git(root, "tag", "v2.0.0")
    plan = build_plan(cwd=root)
    update_changelog(plan, root / "CHANGELOG.md")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "2.0.0"\n', encoding="utf-8"
    )
    # The metadata is now on disk; rerunning the same clean tag checkout
    # must not record it again or release anything.

    recovery = build_plan(cwd=root)

    assert recovery.bump == "none"
    assert recovery.next_version == "2.0.0"
    assert recovery.has_changes is False


def test_release_version_older_than_the_latest_tag_fails_clearly(
    tmp_path, monkeypatch, capsys
):
    root = _repo(tmp_path)
    _git(root, "tag", "v1.2.0")
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "argv", ["release_plan.py", "--release-version", "1.0.1"])

    assert plan_main() == 2

    assert "older than the latest release tag" in capsys.readouterr().out


def test_next_version_never_lags_the_newest_release_tag(tmp_path):
    root = _repo(tmp_path)
    _git(root, "tag", "v2.3.4")
    _commit(root, "fix(ui): repair the tag-collected metadata")

    plan = build_plan(cwd=root)

    assert plan.bump == "patch"
    assert plan.next_version == "2.3.5"
    assert plan.previous_tag == "v2.3.4"


def test_notes_for_a_first_release_without_tags(tmp_path):
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.name", "Release Test")
    _git(tmp_path, "config", "user.email", "release@example.test")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    _commit(tmp_path, "feat(ui): ship the first release")

    plan = build_plan(cwd=tmp_path)

    assert plan.previous_tag is None
    assert plan.next_version == "1.1.0"
    assert plan.notes.startswith("# private-agent v1.1.0")
    assert "## Features" in plan.notes
    assert "ship the first release" in plan.notes


def test_notes_only_cover_commits_after_the_previous_tag(tmp_path):
    root = _repo(tmp_path)

    plan = build_plan(cwd=root)

    assert plan.previous_tag == "v1.0.0"
    assert plan.notes.startswith(f"# private-agent v{plan.next_version}")
    assert "add release notes (#12)" in plan.notes
    assert "initial release" not in plan.notes


def test_notes_for_a_released_tag_skip_the_tagged_commits(tmp_path):
    root = _repo(tmp_path)
    _git(root, "reset", "--hard", "v1.0.0")
    _commit(root, "feat(ui): add the tagged release")
    _git(root, "tag", "v1.1.0")

    plan = build_plan(cwd=root, release_version="1.1.0")

    assert plan.previous_tag == "v1.0.0"
    assert "add the tagged release" in plan.notes
    assert "initial release" not in plan.notes


def test_forced_release_version_skips_automatic_bump(tmp_path):
    root = _repo(tmp_path)
    plan = build_plan(cwd=root, release_version="2.3.4")

    assert plan.next_version == "2.3.4"
    assert plan.bump == "manual"
    assert plan.has_changes is True


def test_curated_release_notes_override_generated_notes(tmp_path):
    root = _repo(tmp_path)
    notes_dir = root / "docs" / "release-notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "v2.0.0.md").write_text(
        "# private-agent v2.0.0\n\n## Highlights\n\n- Curated release detail.\n",
        encoding="utf-8",
    )

    plan = build_plan(cwd=root)

    assert plan.bump == "major"
    assert plan.next_version == "2.0.0"
    assert plan.notes.startswith("# private-agent v2.0.0")
    assert "Curated release detail." in plan.notes
    assert "## Other Changes" not in plan.notes


def test_parse_commit_handles_scope_and_breaking_footer():
    entry = parse_commit(
        Commit(
            sha="abc1234",
            subject="fix(api): narrow timeout",
            body="BREAKING CHANGE: timeout is now required.",
        )
    )
    assert entry.section == "Breaking Changes"
    assert entry.breaking is True
    assert "**api:**" in entry.text
    assert "timeout is now required" in entry.text


def test_notes_include_the_commit_body_not_only_the_subject(tmp_path):
    root = _repo(tmp_path)
    _commit(
        root,
        "fix(ui): keep the ribbon on one line",
        "The ribbon wrapped on an 80-column terminal because the width was\n"
        "read before the resize landed. It now reads the live width.",
    )

    plan = build_plan(cwd=root)

    assert "keep the ribbon on one line" in plan.notes
    assert "read before the resize landed" in plan.notes
    # The body is a note under its bullet, not a second bullet.
    assert "\n\n  The ribbon wrapped" in plan.notes
    assert "\n- The ribbon wrapped" not in plan.notes


def test_notes_drop_trailers_and_tool_footers():
    entry = parse_commit(
        Commit(
            sha="abc1234",
            subject="ci(test): report the failing test",
            body=(
                "The job now keeps its output in a log file.\n\n"
                "Co-authored-by: Someone <someone@example.test>\n"
                "Signed-off-by: Someone <someone@example.test>\n"
                "🤖 Generated with Codebuff"
            ),
        )
    )

    assert entry.details == ("The job now keeps its output in a log file.",)


def test_notes_keep_body_bullet_lists_as_items():
    entry = parse_commit(
        Commit(
            sha="abc1234",
            subject="docs: describe the release flow",
            body="Two steps changed:\n\n- the plan step\n- the notes step",
        )
    )

    assert entry.details == (
        "Two steps changed:",
        "- the plan step",
        "- the notes step",
    )


def test_breaking_footer_is_not_repeated_in_the_notes():
    entry = parse_commit(
        Commit(
            sha="abc1234",
            subject="fix!: remove the legacy flag",
            body="BREAKING CHANGE: the legacy flag is gone.",
        )
    )

    assert entry.details == ()
    assert entry.text.count("the legacy flag is gone") == 1


def test_render_changelog_has_release_heading(tmp_path):
    root = _repo(tmp_path)
    plan = build_plan(cwd=root)
    rendered = render_changelog(plan)

    assert rendered.startswith("# Changelog\n")
    assert "## v2.0.0 - " in rendered
    assert "## Features" in rendered


def test_changelog_update_is_idempotent_for_the_same_release(tmp_path):
    root = _repo(tmp_path)
    plan = build_plan(cwd=root)
    changelog = root / "CHANGELOG.md"

    update_changelog(plan, changelog)
    first = changelog.read_text(encoding="utf-8")
    update_changelog(plan, changelog)

    assert changelog.read_text(encoding="utf-8") == first
    assert first.count(f"## v{plan.next_version} - ") == 1


def test_patch_release_prepends_and_keeps_the_previous_section(tmp_path):
    root = _repo(tmp_path)
    first = build_plan(cwd=root)
    changelog = root / "CHANGELOG.md"
    update_changelog(first, changelog)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "2.0.0"\n', encoding="utf-8"
    )
    _git(root, "add", "pyproject.toml", "CHANGELOG.md")
    _git(root, "commit", "-m", "chore(release): v2.0.0 [skip ci]")
    _git(root, "tag", "v2.0.0")
    _commit(root, "fix(ui): repair the release probe")

    plan = build_plan(cwd=root)
    assert plan.bump == "patch"
    assert plan.next_version == "2.0.1"
    update_changelog(plan, changelog)
    content = changelog.read_text(encoding="utf-8")

    assert content.count("## v2.0.1 - ") == 1
    assert content.count("## v2.0.0 - ") == 1
    assert content.index("## v2.0.1") < content.index("## v2.0.0")
    assert "repair the release probe" in content


def test_no_change_run_writes_no_release_metadata(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    _git(root, "reset", "--hard", "v1.0.0")
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "argv", ["release_plan.py", "--write"])

    assert plan_main() == 0

    assert not (root / "CHANGELOG.md").exists()
    assert read_version(root / "pyproject.toml") == "1.0.0"


def test_planning_fails_loudly_without_git_history(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "1.0.0"\n', encoding="utf-8"
    )

    with pytest.raises(RuntimeError, match="git tag"):
        build_plan(cwd=tmp_path)


def test_branch_tip_recorded_version_makes_rerun_noop(tmp_path):
    root = _repo(tmp_path)
    # Publish a release tag at this immutable commit while pyproject.toml still
    # carries the older version.
    _git(root, "tag", "v2.0.0")

    # Record the release metadata on origin/main, as CD does after publishing.
    _git(root, "checkout", "-b", "release-metadata")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "2.0.0"\n', encoding="utf-8"
    )
    _commit(root, "chore(release): v2.0.0 [skip ci]")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")

    # CD checks out the tagged commit, not the metadata commit.
    _git(root, "checkout", "v2.0.0")

    changelog = root / "CHANGELOG.md"
    update_changelog(build_plan(cwd=root), changelog)
    assert changelog.read_text(encoding="utf-8").count("## v2.0.0 - ") == 1

    # The branch tip records a higher version than this checkout's pyproject,
    # so a rerun must become a no-op instead of recording the release again.
    first = build_plan(cwd=root)
    assert first.current_version == "2.0.0"
    assert first.bump == "none"
    assert first.next_version == "2.0.0"
    assert first.has_changes is False

    update_changelog(first, changelog)
    assert changelog.read_text(encoding="utf-8").count("## v2.0.0 - ") == 1

    second = build_plan(cwd=root)
    assert second.bump == "none"
    assert second.has_changes is False
    update_changelog(second, changelog)
    assert changelog.read_text(encoding="utf-8").count("## v2.0.0 - ") == 1


def test_write_invocation_emits_github_outputs_and_release_notes(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    notes_file = root / "dist" / "release-notes.md"
    github_output = root / "github-output.txt"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "release_plan.py",
            "--write",
            "--notes-file",
            str(notes_file),
            "--github-output",
            str(github_output),
        ],
    )

    assert plan_main() == 0

    assert notes_file.is_file()
    assert "private-agent v2.0.0" in notes_file.read_text(encoding="utf-8")
    output = github_output.read_text(encoding="utf-8")
    assert "version=2.0.0" in output
    assert "tag=v2.0.0" in output
    assert "bump=major" in output
    assert "has_changes=true" in output
    assert "previous_tag=v1.0.0" in output
    assert f"notes_file={notes_file}" in output
    assert read_version(root / "pyproject.toml") == "2.0.0"
    assert (root / "CHANGELOG.md").is_file()


def test_no_change_invocation_leaves_metadata_and_reports_noop(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    _git(root, "reset", "--hard", "v1.0.0")
    monkeypatch.chdir(root)
    notes_file = root / "dist" / "release-notes.md"
    github_output = root / "github-output.txt"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "release_plan.py",
            "--write",
            "--notes-file",
            str(notes_file),
            "--github-output",
            str(github_output),
        ],
    )

    assert plan_main() == 0

    assert not (root / "CHANGELOG.md").exists()
    assert read_version(root / "pyproject.toml") == "1.0.0"
    assert notes_file.is_file()
    assert "_No changes._" in notes_file.read_text(encoding="utf-8")
    output = github_output.read_text(encoding="utf-8")
    assert "version=1.0.0" in output
    assert "bump=none" in output
    assert "has_changes=false" in output


def test_tag_push_invocation_records_forced_version(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    notes_file = root / "dist" / "release-notes.md"
    github_output = root / "github-output.txt"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "release_plan.py",
            "--release-version",
            "v2.0.0",
            "--write",
            "--notes-file",
            str(notes_file),
            "--github-output",
            str(github_output),
        ],
    )

    assert plan_main() == 0

    assert read_version(root / "pyproject.toml") == "2.0.0"
    assert (root / "CHANGELOG.md").is_file()
    output = github_output.read_text(encoding="utf-8")
    assert "version=2.0.0" in output
    assert "tag=v2.0.0" in output
    assert "bump=manual" in output
    assert "has_changes=true" in output


def test_rerun_after_recorded_metadata_is_noop(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    _git(root, "tag", "v2.0.0")
    _git(root, "checkout", "-b", "release-metadata")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "2.0.0"\n', encoding="utf-8"
    )
    _commit(root, "chore(release): v2.0.0 [skip ci]")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "checkout", "v2.0.0")

    changelog = root / "CHANGELOG.md"
    update_changelog(build_plan(cwd=root), changelog)
    assert changelog.read_text(encoding="utf-8").count("## v2.0.0 - ") == 1

    monkeypatch.chdir(root)
    for suffix in ("first", "second"):
        notes_file = root / "dist" / f"release-notes-{suffix}.md"
        github_output = root / f"github-output-{suffix}.txt"
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "release_plan.py",
                "--write",
                "--notes-file",
                str(notes_file),
                "--github-output",
                str(github_output),
            ],
        )

        assert plan_main() == 0
        output = github_output.read_text(encoding="utf-8")
        assert "version=2.0.0" in output
        assert "bump=none" in output
        assert "has_changes=false" in output
        assert changelog.read_text(encoding="utf-8").count("## v2.0.0 - ") == 1


def test_collect_commits_returns_non_merge_commits(tmp_path):
    root = _repo(tmp_path)
    commits = collect_commits("v1.0.0", cwd=root)

    subjects = [commit.subject for commit in commits]
    assert "feat(ui): add release notes (#12)" in subjects
    # Merge commits are excluded from the non-merge collection.
    assert not any("Merge pull request" in subject for subject in subjects)
    assert all(isinstance(commit.sha, str) and commit.sha for commit in commits)


def test_collect_merged_prs_extracts_pull_request_numbers(tmp_path):
    root = _repo(tmp_path)
    merged = collect_merged_prs("v1.0.0", cwd=root)

    assert 42 in merged


def test_body_details_drops_trailers_and_keeps_bullet_lists():
    body = (
        "Summary paragraph.\n\n"
        "- first item\n"
        "- second item\n\n"
        "Co-authored-by: Someone <someone@example.test>\n"
        "🤖 Generated with Codebuff\n"
    )

    details = _body_details(body)

    assert "Summary paragraph." in details
    assert "- first item" in details
    assert "- second item" in details
    assert not any("Co-authored" in detail for detail in details)
    assert not any("Codebuff" in detail for detail in details)


def test_determine_bump_uses_breaking_then_feature_then_patch():
    breaking_entry = parse_commit(
        Commit(sha="a", subject="fix!: remove flag", body="BREAKING CHANGE: gone")
    )
    feature_entry = parse_commit(Commit(sha="b", subject="feat: add thing"))
    fix_entry = parse_commit(Commit(sha="c", subject="fix: repair thing"))

    assert determine_bump([breaking_entry], []) == "major"
    assert determine_bump([feature_entry], []) == "minor"
    assert (
        determine_bump([fix_entry], [Commit(sha="c", subject="fix: repair thing")])
        == "patch"
    )
    assert determine_bump([], []) == "none"


def test_release_notes_override_reads_curated_file(tmp_path):
    root = _repo(tmp_path)
    notes_dir = root / "docs" / "release-notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "v2.0.0.md").write_text("Curated release detail.", encoding="utf-8")

    notes = _release_notes_override("2.0.0", cwd=root)

    assert notes is not None
    assert notes.startswith("# private-agent v2.0.0")
    assert "Curated release detail." in notes
    assert _release_notes_override("9.9.9", cwd=root) is None
