"""Bump the project version in pyproject.toml.

Usage:
    python scripts/bump_version.py [--part patch|minor|major] [--dry-run]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
VERSION_RE = re.compile(r'^(version\s*=\s*")(\d+)\.(\d+)\.(\d+)(")$', re.MULTILINE)


def version_key(version: str) -> tuple[int, int, int]:
    """Return a comparable key for an ``X.Y.Z`` (or ``vX.Y.Z``) version."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if match is None:
        raise ValueError(f"Not a version: {version}")
    return tuple(int(part) for part in match.groups())


def read_version(path: Path = PYPROJECT) -> str:
    text = path.read_text(encoding="utf-8")
    match = VERSION_RE.search(text)
    if match is None:
        raise ValueError(f"No project version found in {path}")
    return f"{match.group(2)}.{match.group(3)}.{match.group(4)}"


def bump_version(version: str, part: str) -> str:
    major, minor, patch = (int(piece) for piece in version.split("."))
    if part == "major":
        major += 1
        minor = 0
        patch = 0
    elif part == "minor":
        minor += 1
        patch = 0
    elif part == "patch":
        patch += 1
    else:
        raise ValueError(f"Unknown version part: {part}")
    return f"{major}.{minor}.{patch}"


def write_version(new_version: str, path: Path = PYPROJECT) -> None:
    text = path.read_text(encoding="utf-8")
    new_text, count = VERSION_RE.subn(
        lambda match: f"{match.group(1)}{new_version}{match.group(5)}",
        text,
        count=1,
    )
    if count != 1:
        raise ValueError(f"Could not update project version in {path}")
    path.write_text(new_text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--part",
        choices=("patch", "minor", "major"),
        default="patch",
        help="Version component to increment (default: patch).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the next version without changing pyproject.toml.",
    )
    args = parser.parse_args()

    current = read_version()
    nxt = bump_version(current, args.part)
    if args.dry_run:
        print(nxt)
        return 0

    write_version(nxt)
    print(nxt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
