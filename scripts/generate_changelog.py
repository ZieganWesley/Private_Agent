"""Generate CHANGELOG.md from Conventional Commits since the last release tag."""

from __future__ import annotations

if __package__:
    from .release_plan import build_plan, render_changelog, update_changelog
else:
    from release_plan import build_plan, render_changelog, update_changelog


def main() -> int:
    plan = build_plan()
    update_changelog(plan)
    print(render_changelog(plan), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
