"""Build the standalone ``private-agent`` binary for the current platform.

The binary is produced with PyInstaller in one-file mode and written to
``dist/`` by default. It bundles the CLI entry point, the source packages and
the packaged resources, so a user can run it without Python installed.

Usage::

    python scripts/build_binary.py --name private-agent-v0.4.6-linux-x86_64

PyInstaller is a build tool, not a runtime dependency. Install it first::

    python -m pip install pyinstaller
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

# Packages under ``src/`` whose modules are imported lazily at runtime. A static
# import graph misses them, so each package is collected in full.
COLLECT_PACKAGES = (
    "agent",
    "code_tasks",
    "config",
    "core",
    "database",
    "diagnostics",
    "hardware",
    "providers",
    "rag",
    "repository_intelligence",
    "resources",
    "sandbox",
    "skills",
    "tools",
    "ui",
    "utils",
)

# Top-level modules shipped from ``src/`` (see [tool.setuptools] py-modules).
HIDDEN_MODULES = (
    "cli",
    "endpoint_legacy",
    "plan_limits",
    "platform_support",
)


def build_command(name: str, outdir: pathlib.Path, workdir: pathlib.Path) -> list[str]:
    """Return the PyInstaller command for one build."""
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        name,
        "--distpath",
        str(outdir),
        "--workpath",
        str(workdir),
        "--specpath",
        str(workdir),
        "--paths",
        str(SRC),
    ]
    for package in COLLECT_PACKAGES:
        if (SRC / package).is_dir():
            command += ["--collect-submodules", package]
    # tiktoken ships encoding data files and plugin modules that must travel
    # with the binary.
    if importlib.util.find_spec("tiktoken") is not None:
        command += ["--collect-all", "tiktoken"]
    if importlib.util.find_spec("tiktoken_ext") is not None:
        command += ["--collect-all", "tiktoken_ext"]
    for module in HIDDEN_MODULES:
        if (SRC / f"{module}.py").is_file():
            command += ["--hidden-import", module]
    resources = SRC / "resources"
    if resources.is_dir():
        command += ["--add-data", f"{resources}{os.pathsep}resources"]
    command.append(str(SRC / "cli.py"))
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--name",
        default="private-agent",
        help="Binary name, without the platform suffix (default: private-agent).",
    )
    parser.add_argument(
        "--outdir",
        type=pathlib.Path,
        default=ROOT / "dist",
        help="Directory for the binary (default: dist/).",
    )
    parser.add_argument(
        "--workdir",
        type=pathlib.Path,
        default=ROOT / "build" / "pyinstaller",
        help="Scratch directory for PyInstaller work files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the PyInstaller command and exit without building.",
    )
    args = parser.parse_args(argv)

    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "error: PyInstaller is not installed. "
            "Run: python -m pip install pyinstaller",
            file=sys.stderr,
        )
        return 2

    outdir = args.outdir.resolve()
    workdir = args.workdir.resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)

    command = build_command(args.name, outdir, workdir)
    if args.dry_run:
        print(" ".join(command))
        return 0

    print(f"Building {args.name} into {outdir}", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    if result.returncode != 0:
        print("error: PyInstaller failed", file=sys.stderr)
        return result.returncode

    binary = outdir / (args.name + (".exe" if os.name == "nt" else ""))
    if not binary.is_file():
        print(f"error: expected binary is missing: {binary}", file=sys.stderr)
        return 1
    print(f"Built {binary} ({binary.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
