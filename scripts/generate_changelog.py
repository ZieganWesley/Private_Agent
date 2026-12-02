"""Generate a Markdown changelog from git history since the last tag."""

from __future__ import annotations

import subprocess
from pathlib import Path


def _run(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def main() -> int:
    try:
        last_tag = _run("describe", "--tags", "--abbrev=0")
    except subprocess.CalledProcessError:
        last_tag = ""
    log_range = f"{last_tag}..HEAD" if last_tag else "HEAD"
    log = _run("log", log_range, "--pretty=format:%s", "--no-merges")
    lines = [f"- {line}" for line in log.splitlines() if line.strip()]
    out = "# Changelog\n\n" + ("\n".join(lines) if lines else "_No changes._") + "\n"
    Path("CHANGELOG.md").write_text(out, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
