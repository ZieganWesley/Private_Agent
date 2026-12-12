"""Derive the next release version and notes from git history.

The module follows Conventional Commits:

* ``feat`` bumps the minor version,
* ``fix``/``perf``/``refactor``/``docs``/``test``/``build``/``ci``/``chore``
  bump the patch version,
* ``!`` after the type or a ``BREAKING CHANGE:`` footer bumps the major version.

Release tags are ``vX.Y.Z`` (a bare ``X.Y.Z`` tag is also accepted for older
releases). Build-only tags such as ``build-<sha>-<run>`` are ignored.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

try:
    from bump_version import (
        VERSION_RE,
        bump_version,
        read_version,
        version_key,
        write_version,
    )
except ModuleNotFoundError:  # Imported as ``scripts.release_plan`` from tests.
    from scripts.bump_version import (
        VERSION_RE,
        bump_version,
        read_version,
        version_key,
        write_version,
    )

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = ROOT / "CHANGELOG.md"


def _project_dir(cwd: Path | str | None = None) -> Path:
    return Path(cwd) if cwd is not None else Path.cwd()


def _pyproject(cwd: Path | str | None = None) -> Path:
    return _project_dir(cwd) / "pyproject.toml"


def _changelog(cwd: Path | str | None = None) -> Path:
    return _project_dir(cwd) / "CHANGELOG.md"


VERSION_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
CONVENTIONAL_RE = re.compile(
    r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^)]*)\))?(?P<breaking>!)?:\s+"
    r"(?P<description>.+)$"
)
BREAKING_RE = re.compile(r"(?im)^BREAKING[ -]CHANGE:\s*(?P<detail>.*)$")
PR_RE = re.compile(r"\(#(\d+)\)|Merge pull request #(\d+)", re.IGNORECASE)
MERGE_PR_RE = re.compile(r"Merge pull request #(\d+)", re.IGNORECASE)
LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d+\.)\s+")
# Commit trailers name who took part in a change; they say nothing about what
# the release does, so they stay out of the notes.
TRAILER_KEYS = frozenset(
    {
        "change-id",
        "closes",
        "co-authored-by",
        "fixes",
        "refs",
        "reported-by",
        "resolves",
        "reviewed-and-tested-by",
        "reviewed-by",
        "signed-off-by",
        "tested-by",
    }
)
TRAILER_RE = re.compile(r"^(?P<key>[A-Za-z][A-Za-z0-9-]*):\s*(?P<value>.*)$")

SECTION_ORDER = (
    "Breaking Changes",
    "Features",
    "Bug Fixes",
    "Performance",
    "Refactors",
    "Documentation",
    "Tests",
    "Build & Maintenance",
    "Other Changes",
)
SECTION_BY_TYPE = {
    "feat": "Features",
    "fix": "Bug Fixes",
    "perf": "Performance",
    "refactor": "Refactors",
    "docs": "Documentation",
    "test": "Tests",
    "tests": "Tests",
    "build": "Build & Maintenance",
    "ci": "Build & Maintenance",
    "chore": "Build & Maintenance",
    "style": "Build & Maintenance",
}


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str = ""


@dataclass(frozen=True)
class Entry:
    section: str
    text: str
    pr: int | None = None
    breaking: bool = False
    details: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReleasePlan:
    current_version: str
    previous_tag: str | None
    next_version: str
    bump: str
    has_changes: bool
    entries: tuple[Entry, ...]
    merged_prs: tuple[int, ...]
    notes: str


def _git(args: list[str], *, cwd: Path | str | None = None) -> str:
    """Run one git command, failing loudly instead of hiding history errors.

    A release must never be derived from an incomplete history: a missing tag
    fetch, a shallow clone or a bad ref would otherwise look like "no changes"
    and silently skip the release.
    """
    try:
        return subprocess.check_output(
            ["git", *args], cwd=cwd, text=True, stderr=subprocess.PIPE
        ).strip()
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip().splitlines()
        reason = detail[-1] if detail else f"exit status {exc.returncode}"
        raise RuntimeError(f"git {' '.join(args)} failed: {reason}") from exc


def _version_tuple(value: str) -> tuple[int, int, int]:
    match = VERSION_TAG_RE.match(value)
    if match is None:
        raise ValueError(f"Not a release tag or version: {value}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _branch_tip_version(cwd: Path | str | None = None) -> str | None:
    """Return the version recorded on ``origin/main`` when it is available.

    A metadata commit lands on the branch tip, after the tag commit, so a
    re-run from a clean tag checkout must compare against that tip rather than
    the tag commit's own (immutable) pyproject.toml.
    """
    try:
        text = _git(["show", "refs/remotes/origin/main:pyproject.toml"], cwd=cwd)
    except RuntimeError:
        return None
    match = VERSION_RE.search(text)
    if match is None:
        return None
    return f"{match.group(2)}.{match.group(3)}.{match.group(4)}"


def release_tags(*, cwd: Path | str | None = None) -> list[str]:
    """Return release tags merged into HEAD, newest semver first."""
    output = _git(["tag", "--merged", "HEAD"], cwd=cwd)
    tags = [
        line.strip()
        for line in output.splitlines()
        if VERSION_TAG_RE.match(line.strip())
    ]
    return sorted(
        tags, key=lambda tag: (_version_tuple(tag), tag.startswith("v")), reverse=True
    )


def collect_commits(
    from_ref: str | None, to_ref: str = "HEAD", *, cwd: Path | str | None = None
) -> list[Commit]:
    range_spec = f"{from_ref}..{to_ref}" if from_ref else to_ref
    output = _git(
        ["log", range_spec, "--no-merges", "--pretty=format:%h%x1f%s%x1f%b%x1e"],
        cwd=cwd,
    )
    commits: list[Commit] = []
    for record in output.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split("\x1f", 2)
        if len(parts) < 2:
            continue
        sha, subject = parts[0], parts[1]
        body = parts[2] if len(parts) > 2 else ""
        commits.append(Commit(sha=sha, subject=subject, body=body))
    return commits


def collect_merged_prs(
    from_ref: str | None, to_ref: str = "HEAD", *, cwd: Path | str | None = None
) -> list[int]:
    range_spec = f"{from_ref}..{to_ref}" if from_ref else to_ref
    output = _git(["log", range_spec, "--merges", "--pretty=format:%s"], cwd=cwd)
    numbers: set[int] = set()
    for line in output.splitlines():
        match = MERGE_PR_RE.search(line)
        if match:
            numbers.add(int(match.group(1)))
    return sorted(numbers)


def _body_details(body: str) -> tuple[str, ...]:
    """Turn a commit body into note paragraphs that explain the change.

    Git hard-wraps the body, so each block is joined back into one paragraph.
    A block that holds a bullet list keeps one line per item. Trailers and tool
    footers are dropped: they record who made the commit, not what it changes.
    """
    details: list[str] = []
    for block in re.split(r"\n\s*\n", body.strip()):
        text = block.strip()
        if not text:
            continue
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            continue
        match = TRAILER_RE.match(lines[0])
        if match and match.group("key").lower() in TRAILER_KEYS:
            continue
        if all(line.startswith("🤖") for line in lines):
            continue
        lines = [
            line
            for line in lines
            if not (
                (trailer := TRAILER_RE.match(line))
                and trailer.group("key").lower() in TRAILER_KEYS
            )
            and not line.startswith("🤖")
            and not BREAKING_RE.match(line)
        ]
        if not lines:
            continue
        if any(LIST_ITEM_RE.match(line) for line in lines):
            item = ""
            for line in lines:
                if LIST_ITEM_RE.match(line):
                    if item:
                        details.append(item)
                    item = line
                else:
                    item = f"{item} {line}".strip()
            if item:
                details.append(item)
            continue
        details.append(" ".join(lines))
    return tuple(details)


def parse_commit(commit: Commit) -> Entry:
    """Turn one commit into a changelog entry and its semver section."""
    breaking_footer = BREAKING_RE.search(commit.body)
    breaking = bool(breaking_footer)
    match = CONVENTIONAL_RE.match(commit.subject)
    pr_match = PR_RE.search(commit.subject)
    pr = int(pr_match.group(1) or pr_match.group(2)) if pr_match else None

    if match is None:
        section = "Breaking Changes" if breaking else "Other Changes"
        description = commit.subject.strip() or "(no description)"
    else:
        kind = match.group("type").lower()
        scope = (match.group("scope") or "").strip()
        description = match.group("description").strip()
        if scope:
            description = f"**{scope}:** {description}"
        breaking = breaking or bool(match.group("breaking"))
        section = (
            "Breaking Changes"
            if breaking
            else SECTION_BY_TYPE.get(kind, "Other Changes")
        )

    if breaking_footer and breaking_footer.group("detail").strip():
        description = f"{description} — {breaking_footer.group('detail').strip()}"
    if pr:
        description = PR_RE.sub("", description).strip()
    suffix = f" (#{pr})" if pr else ""
    return Entry(
        section=section,
        text=f"{description}{suffix}",
        pr=pr,
        breaking=breaking,
        details=_body_details(commit.body),
    )


def determine_bump(entries: list[Entry], commits: list[Commit]) -> str:
    if any(entry.breaking for entry in entries):
        return "major"
    if any(entry.section == "Features" for entry in entries):
        return "minor"
    if commits:
        return "patch"
    return "none"


def _release_notes_override(version: str, cwd: Path | str | None = None) -> str | None:
    """Return curated release notes committed under ``docs/release-notes``.

    A maintainer can commit ``docs/release-notes/vX.Y.Z.md`` to give a release
    a hand-written, detailed description instead of the generated commit
    list. The file must start with a Markdown heading; a missing heading is
    added so the changelog renderer can split it from its body.
    """
    path = _project_dir(cwd) / "docs" / "release-notes" / f"v{version}.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    if not text.startswith("#"):
        text = f"# private-agent v{version}\n\n{text}"
    return text.rstrip() + "\n"


def _render_item(entry: Entry) -> str:
    """Render one bullet, with the commit body as an indented note."""
    item = f"- {entry.text}"
    for detail in entry.details:
        item += f"\n\n  {detail}"
    return item


def _render_notes(
    version: str, entries: tuple[Entry, ...], merged_prs: tuple[int, ...]
) -> str:
    blocks = [f"# private-agent v{version}"]
    for section in SECTION_ORDER:
        section_entries = [entry for entry in entries if entry.section == section]
        if not section_entries:
            continue
        items = "\n".join(_render_item(entry) for entry in section_entries)
        blocks.append(f"## {section}\n\n{items}")
    if merged_prs:
        listed = "\n".join(f"- #{number}" for number in merged_prs)
        blocks.append(f"## Merged Pull Requests\n\n{listed}")
    if len(blocks) == 1:
        blocks.append("_No changes._")
    return "\n\n".join(blocks).rstrip() + "\n"


def build_plan(
    *,
    current_version: str | None = None,
    from_ref: str | None = None,
    to_ref: str = "HEAD",
    release_version: str | None = None,
    cwd: Path | str | None = None,
) -> ReleasePlan:
    """Build a release plan from a commit range and the project version."""
    recorded_version = current_version or read_version(_pyproject(cwd))
    if current_version is None:
        tip_version = _branch_tip_version(cwd)
        if tip_version is not None and version_key(tip_version) > version_key(
            recorded_version
        ):
            recorded_version = tip_version
    version = recorded_version
    tags = release_tags(cwd=cwd)
    latest_tag = tags[0] if tags else None
    if latest_tag and version_key(latest_tag) > version_key(version):
        # pyproject.toml can lag behind the newest release tag, e.g. after a
        # tag-push release. Bump from the newer base so deriving the next
        # version can never produce a version below an existing tag.
        version = latest_tag.lstrip("v")
    # A release older than a tag already merged into HEAD would produce a
    # backwards version and an empty or misplaced changelog section.
    if (
        release_version
        and latest_tag
        and version_key(release_version) < version_key(latest_tag)
    ):
        raise ValueError(
            f"release version {release_version} is older than the latest "
            f"release tag {latest_tag}"
        )

    # A GitHub Release can be published while the metadata commit that records
    # it fails. A rerun then saw no commits after the tag and skipped
    # silently, leaving pyproject.toml and CHANGELOG.md behind forever.
    # Detect that checkout and record the published tag's metadata instead.
    recovering = (
        latest_tag is not None
        and release_version is None
        and from_ref is None
        and to_ref == "HEAD"
        and version_key(latest_tag) > version_key(recorded_version)
        and _git(["rev-parse", "HEAD"], cwd=cwd)
        == _git(["rev-parse", f"refs/tags/{latest_tag}^{{commit}}"], cwd=cwd)
    )
    if recovering:
        previous_tag = tags[1] if len(tags) > 1 else None
    else:
        previous_tag = from_ref or latest_tag
        # When the workflow was triggered by a tag push, that tag is already
        # merged into HEAD; compare against the previous release instead.
        if (
            release_version
            and previous_tag
            and VERSION_TAG_RE.match(previous_tag)
            and previous_tag.lstrip("v") == release_version.lstrip("v")
        ):
            previous_tag = tags[1] if len(tags) > 1 else None

    commits = collect_commits(previous_tag, to_ref, cwd=cwd)
    entries = tuple(parse_commit(commit) for commit in commits)
    merged_prs = tuple(collect_merged_prs(previous_tag, to_ref, cwd=cwd))
    subject_prs = {entry.pr for entry in entries if entry.pr is not None}
    merged_prs = tuple(sorted(set(merged_prs) | subject_prs))

    if recovering:
        next_version = latest_tag.lstrip("v")
        bump = "recovery"
        has_changes = True
    elif release_version:
        next_version = release_version.lstrip("v")
        bump = "manual"
        has_changes = True
    else:
        bump = determine_bump(list(entries), commits)
        next_version = version if bump == "none" else bump_version(version, bump)
        has_changes = bump != "none"

    notes = _release_notes_override(next_version, cwd) or _render_notes(
        next_version, entries, merged_prs
    )
    return ReleasePlan(
        current_version=version,
        previous_tag=previous_tag,
        next_version=next_version,
        bump=bump,
        has_changes=has_changes,
        entries=entries,
        merged_prs=merged_prs,
        notes=notes,
    )


def render_changelog(plan: ReleasePlan, *, released_on: date | None = None) -> str:
    """Render a complete CHANGELOG.md for one release."""
    day = (released_on or date.today()).isoformat()
    body = plan.notes.split("\n", 1)[1].lstrip() if "\n" in plan.notes else ""
    return f"# Changelog\n\n## v{plan.next_version} - {day}\n\n{body}"


def update_changelog(plan: ReleasePlan, path: Path = CHANGELOG) -> None:
    """Prepend the release section once, preserving older changelog entries."""
    heading = f"## v{plan.next_version} - "
    existing = path.read_text(encoding="utf-8") if path.exists() else "# Changelog\n"
    if heading in existing:
        return
    body = plan.notes.split("\n", 1)[1].lstrip() if "\n" in plan.notes else ""
    section = f"## v{plan.next_version} - {date.today().isoformat()}\n\n{body}"
    old = existing.strip()
    if old.startswith("# Changelog"):
        old = old[len("# Changelog") :].lstrip()
    content = "# Changelog\n\n" + section.strip()
    if old:
        content += "\n\n" + old.strip()
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def write_notes(plan: ReleasePlan, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(plan.notes, encoding="utf-8")


def _write_github_output(path: Path, plan: ReleasePlan, notes_file: str | None) -> None:
    values = {
        "version": plan.next_version,
        "tag": f"v{plan.next_version}",
        "bump": plan.bump,
        "has_changes": str(plan.has_changes).lower(),
        "previous_tag": plan.previous_tag or "",
        "notes_file": notes_file or "",
    }
    with path.open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-version")
    parser.add_argument("--from-ref")
    parser.add_argument("--to-ref", default="HEAD")
    parser.add_argument("--release-version")
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write the version bump, changelog and notes files.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print without writing files."
    )
    parser.add_argument("--notes-file")
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.dry_run and args.write:
        parser.error("--dry-run cannot be combined with --write")

    try:
        plan = build_plan(
            current_version=args.current_version,
            from_ref=args.from_ref,
            to_ref=args.to_ref,
            release_version=args.release_version,
        )
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    notes_file = args.notes_file
    if args.write and plan.has_changes:
        # A run without changes must not create or rewrite release metadata:
        # writing the current version would leave a "no changes" section that
        # a later real release for that version would then keep.
        write_version(plan.next_version, _pyproject())
        update_changelog(plan, _changelog())
    if args.write and notes_file:
        write_notes(plan, Path(notes_file))
    if args.github_output is not None:
        _write_github_output(args.github_output, plan, notes_file)

    if args.json:
        print(
            json.dumps(
                {
                    "current_version": plan.current_version,
                    "previous_tag": plan.previous_tag,
                    "version": plan.next_version,
                    "bump": plan.bump,
                    "has_changes": plan.has_changes,
                    "notes": plan.notes,
                },
                indent=2,
            )
        )
    else:
        print(f"Version: {plan.next_version}")
        print(f"Bump: {plan.bump}")
        print(f"Previous tag: {plan.previous_tag or '(none)'}")
        print()
        print(plan.notes, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
