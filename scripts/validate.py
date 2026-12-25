"""Run the CI checks and installed-CLI smoke flows from one local command.

Every step matches a job in ``.github/workflows/CI.yml``: Ruff lint and format,
MyPy, the import-time budget, the test suite, Bandit and pip-audit, the
performance gate, and a real installed-CLI smoke run (help, doctor dry-run and
a headless JSON debug-model prompt). Steps run in order and all results are
reported at the end, so one failing check does not hide the others.

Usage:
    python scripts/validate.py
    python scripts/validate.py --skip-perf --skip-tests
    python scripts/validate.py --skip-static --skip-audit
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[1]
MEMORY_LIMIT_BYTES = 2_400_000 * 1024
PIP_AUDIT_IGNORES = (
    "PYSEC-2026-311",
    "PYSEC-2026-3813",
    "PYSEC-2026-3814",
    "PYSEC-2026-3815",
    "PYSEC-2026-4403",
    "PYSEC-2026-4404",
    "PYSEC-2026-4405",
    "PYSEC-2026-4406",
    # pillow 13.0.0 has one advisory with no fixed version published yet.
    "CVE-2026-137940",
)
HEADLESS_REPLY = "hello from debug model"


@dataclass(frozen=True)
class Step:
    name: str
    command: tuple[str, ...]
    limit_memory: bool = False


def _tool(name: str) -> str:
    """Resolve a console script next to this interpreter, then on PATH."""
    sibling = pathlib.Path(sys.executable).with_name(name)
    if sibling.exists():
        return str(sibling)
    return shutil.which(name) or name


def _memory_limiter() -> None:
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))


def _cli_command() -> list[str]:
    sibling = pathlib.Path(sys.executable).with_name("private-agent")
    if sibling.exists():
        return [str(sibling)]
    found = shutil.which("private-agent")
    if found:
        return [found]
    return [sys.executable, "-c", "import cli; cli.main()"]


def validate_headless_output(
    stdout: str,
    prompt_text: str,
    *,
    expected_response: str = HEADLESS_REPLY,
) -> list[str]:
    """Return problems found in a headless JSON run and its prompt dump."""
    problems: list[str] = []
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        return ["headless stdout is empty"]
    records: list[dict] = []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"stdout line is not JSON: {line!r}")
            continue
        if not isinstance(record, dict):
            problems.append(f"stdout JSON is not an object: {line!r}")
            continue
        if record.get("schema_version") != 1:
            problems.append(f"bad schema_version: {record.get('schema_version')!r}")
        records.append(record)
    if not any(record.get("response") == expected_response for record in records):
        problems.append(f"no response line with {expected_response!r}")
    rows = [line for line in prompt_text.splitlines() if line.strip()]
    prompt_rows: list[dict] = []
    for line in rows:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"prompt dump line is not JSON: {line!r}")
            continue
        if isinstance(row, dict):
            prompt_rows.append(row)
    if not prompt_rows or not any(row.get("messages") for row in prompt_rows):
        problems.append("prompt dump is empty")
    return problems


def _run_command(step: Step) -> bool:
    print(f"\n==> {step.name}: {' '.join(step.command)}", flush=True)
    try:
        completed = subprocess.run(
            step.command,
            cwd=ROOT,
            check=False,
            preexec_fn=_memory_limiter if step.limit_memory else None,
        )
    except OSError as exc:
        print(f"FAILED {step.name}: {exc}", flush=True)
        return False
    if completed.returncode != 0:
        print(f"FAILED {step.name} (exit {completed.returncode})", flush=True)
        return False
    return True


def _run_cli_smoke() -> bool:
    """Run the installed CLI: help, doctor dry-run and headless JSON."""
    print("\n==> CLI smoke: --help, --doctor --dry-run, --debug-model JSON", flush=True)
    cli = _cli_command()
    with tempfile.TemporaryDirectory(prefix="private-agent-smoke-") as home:
        environment = os.environ.copy()
        environment["HOME"] = home
        environment["XDG_CONFIG_HOME"] = str(pathlib.Path(home) / ".config")
        for key in ("PRIVATE_AGENT_CONFIG", "PRIVATE_AGENT_DEBUG_MODEL_PROMPT"):
            environment.pop(key, None)

        def run(arguments: list[str], *, input_text: str | None = None):
            return subprocess.run(
                [*cli, *arguments],
                cwd=ROOT,
                env=environment,
                input=input_text,
                text=True,
                capture_output=True,
                check=False,
                timeout=180,
            )

        problems: list[str] = []
        help_run = run(["--help"])
        if help_run.returncode != 0:
            problems.append(f"--help exited {help_run.returncode}")
        elif "--debug-model" not in help_run.stdout:
            problems.append("--help does not list --debug-model")

        doctor_run = run(["--doctor", "--dry-run"])
        if doctor_run.returncode != 0:
            problems.append(f"--doctor --dry-run exited {doctor_run.returncode}")
        elif not (doctor_run.stdout + doctor_run.stderr).strip():
            problems.append("--doctor --dry-run printed nothing")

        prompt_path = pathlib.Path(home) / "prompts.jsonl"
        environment["PRIVATE_AGENT_DEBUG_MODEL_PROMPT"] = str(prompt_path)
        headless_run = run(
            ["--debug-model", "-p", "say hello", "--output", "json"],
            input_text=HEADLESS_REPLY + "\n",
        )
        if headless_run.returncode != 0:
            problems.append(f"headless run exited {headless_run.returncode}")
        prompt_text = (
            prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
        )
        problems.extend(validate_headless_output(headless_run.stdout, prompt_text))
    if problems:
        for problem in problems:
            print(f"FAILED CLI smoke: {problem}", flush=True)
        return False
    return True


def _run_audit() -> list[tuple[str, bool]]:
    results: list[tuple[str, bool]] = []
    results.append(
        (
            "bandit",
            _run_command(
                Step("bandit", (_tool("bandit"), "-r", "src", "-c", ".bandit"))
            ),
        )
    )
    uv = shutil.which("uv")
    if uv is None:
        print("\n==> pip-audit: skipped (uv is not installed)", flush=True)
        results.append(("pip-audit", True))
        return results
    with tempfile.TemporaryDirectory(prefix="private-agent-audit-") as temporary:
        requirements = pathlib.Path(temporary) / "req_all.txt"
        compile_step = Step(
            "pip-audit resolve",
            (
                uv,
                "pip",
                "compile",
                "pyproject.toml",
                "--extra",
                "all",
                "-o",
                str(requirements),
            ),
        )
        if not _run_command(compile_step):
            results.append(("pip-audit", False))
            return results
        ignores: list[str] = []
        for advisory in PIP_AUDIT_IGNORES:
            ignores.extend(["--ignore-vuln", advisory])
        results.append(
            (
                "pip-audit",
                _run_command(
                    Step(
                        "pip-audit",
                        (
                            _tool("pip-audit"),
                            "-r",
                            str(requirements),
                            *ignores,
                        ),
                    )
                ),
            )
        )
    return results


def build_steps(
    *,
    static: bool = True,
    tests: bool = True,
    smoke: bool = True,
    perf: bool = True,
) -> list[Step]:
    steps: list[Step] = []
    if static:
        steps.extend(
            [
                Step("ruff check", (_tool("ruff"), "check", ".")),
                Step("ruff format", (_tool("ruff"), "format", "--check", ".")),
                Step("mypy", (_tool("mypy"),)),
                Step(
                    "import budget",
                    (sys.executable, str(ROOT / "scripts" / "check_import_budget.py")),
                ),
            ]
        )
    if tests:
        steps.append(
            Step(
                "pytest",
                (sys.executable, "-m", "pytest", "-q"),
                limit_memory=True,
            )
        )
    if smoke:
        steps.append(Step("CLI smoke", ()))
    if perf:
        steps.append(
            Step(
                "performance gate",
                (sys.executable, str(ROOT / "scripts" / "perf_check.py"), "--check"),
            )
        )
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-static", action="store_true")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--skip-smoke", action="store_true")
    parser.add_argument("--skip-perf", action="store_true")
    parser.add_argument("--skip-audit", action="store_true")
    arguments = parser.parse_args(argv)

    failures: list[str] = []
    for step in build_steps(
        static=not arguments.skip_static,
        tests=not arguments.skip_tests,
        smoke=not arguments.skip_smoke,
        perf=not arguments.skip_perf,
    ):
        passed = _run_cli_smoke() if step.name == "CLI smoke" else _run_command(step)
        if not passed:
            failures.append(step.name)
    if not arguments.skip_audit:
        for name, passed in _run_audit():
            if not passed:
                failures.append(name)

    print("\n==> Validation summary", flush=True)
    if failures:
        print("Failed: " + ", ".join(failures), flush=True)
        return 1
    print("All selected checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
