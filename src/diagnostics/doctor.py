"""Doctor: dependency, configuration, environment and resource diagnostics."""

from __future__ import annotations

import configparser
import contextlib
import copy
import difflib
import importlib.util
import json
import os
import platform
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from rich.text import Text

from platform_support import (
    detect_distribution,
    detect_platform,
    format_install_command,
    system_dependency_status,
)
from ui.console import confirm_prompt_text, console
from ui.status_view import StatusSection, status_panel

ENDPOINT_PROBE_TIMEOUT_SECONDS = 0.75

LIBRARY_GROUPS: dict[str, dict[str, str]] = {
    "essential": {
        "httpx": "HTTP client",
        "rich": "Terminal UI",
        "prompt_toolkit": "Interactive prompts",
        "pydantic": "Settings validation",
        "yaml": "Configuration parsing",
        "sqlite3": "Local database (stdlib)",
    },
    "rag": {
        "langchain_chroma": "Local RAG vector store",
        "pypdf": "PDF document loading",
        "rank_bm25": "BM25 retrieval",
    },
    "media": {
        "cv2": "Webcam/image capture (media extra)",
        "PIL": "Image processing (media extra)",
        "sounddevice": "Microphone capture (media extra)",
        "faster_whisper": "Local speech transcription (media extra)",
    },
    "ollama": {
        "langchain_ollama": "Ollama provider support",
        "ollama": "Ollama client",
    },
    "debug": {
        "pytest": "Test runner",
        "ruff": "Linter/formatter",
        "mypy": "Type checker",
    },
}

REQUIRED_DEPENDENCIES = LIBRARY_GROUPS["essential"]
OPTIONAL_DEPENDENCIES = {
    "tree_sitter": "Repository intelligence parsing",
    "langchain_chroma": LIBRARY_GROUPS["rag"]["langchain_chroma"],
    "faster_whisper": LIBRARY_GROUPS["media"]["faster_whisper"],
    "cv2": LIBRARY_GROUPS["media"]["cv2"],
    "sounddevice": LIBRARY_GROUPS["media"]["sounddevice"],
    "PIL": LIBRARY_GROUPS["media"]["PIL"],
}


def check_dependencies() -> dict[str, list[str]]:
    missing_required: list[str] = []
    missing_optional: list[str] = []
    for module, description in REQUIRED_DEPENDENCIES.items():
        try:
            __import__(module)
        except Exception:  # noqa: BLE001 - import probe
            missing_required.append(f"{module} ({description})")
    for module, description in OPTIONAL_DEPENDENCIES.items():
        try:
            __import__(module)
        except Exception:  # noqa: BLE001 - import probe
            missing_optional.append(f"{module} ({description})")
    return {"required": missing_required, "optional": missing_optional}


def _module_present(module: str) -> bool:
    """Return whether a module is installed without importing it."""
    try:
        return importlib.util.find_spec(module) is not None
    except ImportError, ValueError:
        return False


def resolve_libraries() -> dict[str, dict[str, list[str]]]:
    """Resolve which libraries are present, grouped by their purpose."""
    result: dict[str, dict[str, list[str]]] = {}
    for purpose, modules in LIBRARY_GROUPS.items():
        status: dict[str, list[str]] = {"available": [], "missing": []}
        for module, description in modules.items():
            key = "available" if _module_present(module) else "missing"
            status[key].append(f"{module} ({description})")
        result[purpose] = status
    return result


@dataclass(frozen=True)
class ConfigProblem:
    """One problem found while validating the configuration file."""

    severity: str  # "error" or "warning"
    message: str


def _config_path() -> Path:
    from config import resolve_config_path

    return resolve_config_path()


def _type_label(value: Any) -> str:
    if value is None:
        return "null"
    return type(value).__name__


def _matches_default_type(value: Any, default: Any) -> bool:
    """Return whether a configured value fits the type of its default."""
    if isinstance(default, bool):
        if isinstance(value, bool):
            return True
        # configured_bool() also accepts the usual textual spellings.
        return isinstance(value, str) and value.strip().lower() in {
            "true",
            "false",
            "1",
            "0",
            "yes",
            "no",
            "on",
            "off",
        }
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, list):
        return isinstance(value, list)
    if isinstance(default, dict):
        return isinstance(value, dict)
    return value is None or default is None


def check_config_file(path: Path | None = None) -> list[ConfigProblem]:
    """Validate the user's configuration file without loading it into the app.

    Returns an empty list when the file is missing (it is created with defaults on
    first run) or when it is structurally valid.
    """
    from config import DEFAULT_CONFIG, parse_config_text

    path = _config_path() if path is None else Path(path)
    problems: list[ConfigProblem] = []
    if not path.exists():
        problems.append(
            ConfigProblem(
                "warning",
                f"{path} does not exist yet; it will be created with defaults.",
            )
        )
        return problems
    if path.is_dir():
        problems.append(ConfigProblem("error", f"{path} is a directory, not a file."))
        return problems
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        problems.append(ConfigProblem("error", f"Cannot read {path}: {exc}"))
        return problems
    if not text.strip():
        problems.append(
            ConfigProblem("warning", f"{path} is empty; defaults are used.")
        )
        return problems
    try:
        config = parse_config_text(text)
    except json.JSONDecodeError as exc:
        problems.append(
            ConfigProblem(
                "error",
                f"{path} is not valid JSON: {exc.msg} "
                f"(line {exc.lineno}, column {exc.colno}).",
            )
        )
        return problems
    except (configparser.Error, ValueError, OSError) as exc:
        detail = str(exc).splitlines()[0] or type(exc).__name__
        problems.append(
            ConfigProblem(
                "error",
                f"{path} is not valid configuration: {detail}.",
            )
        )
        return problems
    if not isinstance(config, dict):
        problems.append(
            ConfigProblem(
                "error",
                f"{path} must contain a configuration object, "
                f"found {_type_label(config)}.",
            )
        )
        return problems

    for section, default_section in DEFAULT_CONFIG.items():
        if section not in config:
            continue
        value = config[section]
        if not isinstance(default_section, dict):
            if not _matches_default_type(value, default_section):
                problems.append(
                    ConfigProblem(
                        "error",
                        f"{section} must be {_type_label(default_section)}, "
                        f"found {_type_label(value)}.",
                    )
                )
            continue
        if not isinstance(value, dict):
            problems.append(
                ConfigProblem(
                    "error",
                    f"{section} must be a JSON object, found {_type_label(value)}.",
                )
            )
            continue
        for key, default_value in default_section.items():
            if key not in value:
                continue
            if not _matches_default_type(value[key], default_value):
                problems.append(
                    ConfigProblem(
                        "error",
                        f"{section}.{key} must be {_type_label(default_value)}, "
                        f"found {_type_label(value[key])}.",
                    )
                )
    return problems


def _read_proc_meminfo_total_gb() -> float | None:
    """Read total physical memory, trying Linux /proc/meminfo then POSIX sysconf."""
    # Linux /proc/meminfo
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) < 2:
                        return None
                    kilobytes = int(parts[1])
                    return round(kilobytes * 1024 / (1024**3), 2)
    except OSError, ValueError, IndexError:
        pass
    # POSIX fallback (macOS and other Unix-like systems)
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return round(pages * page_size / (1024**3), 2)
    except OSError, ValueError, AttributeError:
        pass
    # macOS sysctl fallback
    try:
        import subprocess

        out = subprocess.check_output(
            ["sysctl", "-n", "hw.memsize"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        return round(int(out) / (1024**3), 2)
    except Exception:  # noqa: BLE001 - sysctl is optional and may be missing
        return None
    return None


def analyze_machine() -> dict[str, Any]:
    memory_gb: float | None = None
    cpu_count = os.cpu_count() or 1
    try:
        import psutil

        memory_gb = round(psutil.virtual_memory().total / (1024**3), 2)
        cpu_count = psutil.cpu_count(logical=True) or cpu_count
    except Exception:  # noqa: BLE001 - psutil may be unavailable
        memory_gb = _read_proc_meminfo_total_gb()
    disk = shutil.disk_usage(str(Path.home()))
    return {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_count": cpu_count,
        "memory_gb": memory_gb,
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "home": str(Path.home()),
    }


def recommend_config(info: dict[str, Any]) -> dict[str, Any]:
    cpu = int(info.get("cpu_count") or 1)
    mem = info.get("memory_gb") or 4.0
    if mem >= 16 and cpu >= 8:
        profile = "high"
    elif mem >= 8 and cpu >= 4:
        profile = "medium"
    else:
        profile = "low"
    profiles = {
        "low": {
            "max_context_tokens": 4096,
            "max_tool_iterations": 8,
            "rag_context_results": 3,
            "max_memory_context_tokens": 600,
        },
        "medium": {
            "max_context_tokens": 8192,
            "max_tool_iterations": 12,
            "rag_context_results": 5,
            "max_memory_context_tokens": 1200,
        },
        "high": {
            "max_context_tokens": 16384,
            "max_tool_iterations": 20,
            "rag_context_results": 8,
            "max_memory_context_tokens": 2400,
        },
    }
    return {"profile": profile, "settings": profiles[profile]}


def probe_endpoint(
    base_url: str,
    *,
    timeout: float = ENDPOINT_PROBE_TIMEOUT_SECONDS,
    client_factory=None,
) -> str:
    """Return a short reachability label for one configured endpoint."""
    factory = client_factory or (lambda **kwargs: httpx.Client(**kwargs))
    client = None
    try:
        client = factory(timeout=timeout)
        response = client.get(f"{base_url.rstrip('/')}/models")
        if response.status_code == 200:
            return "reachable"
        return f"HTTP {response.status_code}"
    except Exception as exc:  # noqa: BLE001 - doctor must not fail on a probe
        return f"unreachable ({type(exc).__name__})"
    finally:
        if client is not None and hasattr(client, "close"):
            with contextlib.suppress(Exception):
                client.close()


def configured_endpoints() -> list[dict[str, Any]]:
    """Return the endpoints resolved from configuration, with live status."""
    try:
        from config import APP_CONFIG
        from providers.endpoints import EndpointRegistry
    except Exception:  # noqa: BLE001 - doctor must not fail on config errors
        return []
    registry = EndpointRegistry.from_config(APP_CONFIG)
    rows = []
    for endpoint in registry.endpoints:
        rows.append(
            {
                "name": endpoint.name,
                "base_url": endpoint.base_url,
                "roles": ", ".join(endpoint.roles),
                "enabled": endpoint.enabled,
                "models": len(endpoint.models),
                "status": probe_endpoint(endpoint.base_url)
                if endpoint.enabled
                else "disabled",
            }
        )
    return rows


def missing_system_dependencies() -> list[dict[str, str | bool]]:
    """Return required system tools that are not installed."""
    return [
        item
        for item in system_dependency_status(detect_platform())
        if not item["available"]
    ]


def system_dependency_fix_command() -> str:
    """Return an install command for missing system dependencies."""
    missing = missing_system_dependencies()
    if not missing:
        return ""
    distro = detect_distribution()
    return format_install_command(
        [str(item["package"]) for item in missing], distro.package_manager
    )


def _status_label(value: str, level: str) -> Text:
    """Return a status cell; values are literal, only the style is markup."""
    from ui.console import resolve_style

    return Text(value, style=resolve_style(level))


def doctor_sections() -> tuple[StatusSection, ...]:
    """Collect the doctor's report as one section list (shared with /status)."""
    platform_info = detect_platform()
    distro = detect_distribution()
    deps = check_dependencies()
    endpoints = configured_endpoints()
    info = analyze_machine()
    problems = check_config_file()

    dependency_rows: list[tuple[object, object]] = []
    if deps["required"]:
        dependency_rows.extend(
            (_status_label("MISSING (required)", "error"), item)
            for item in deps["required"]
        )
    else:
        dependency_rows.append(
            (_status_label("OK", "success"), "All required dependencies present")
        )
    dependency_rows.extend(
        (_status_label("OPTIONAL", "warning"), item) for item in deps["optional"]
    )

    system_rows = [
        (
            str(item["tool"]),
            str(item["package"]),
            _status_label("available", "success")
            if item["available"]
            else _status_label("missing", "error"),
        )
        for item in system_dependency_status(platform_info)
    ]

    endpoint_rows = [
        (
            str(endpoint["name"]),
            str(endpoint["base_url"]),
            str(endpoint["roles"]),
            str(endpoint["models"]),
            str(endpoint["status"]),
        )
        for endpoint in endpoints
    ] or [
        (
            "none",
            "-",
            "-",
            "-",
            "add models.endpoints or models.local_openai_compatible_endpoints",
        )
    ]

    config_rows: list[tuple[object, object]] = []
    if not problems:
        config_rows.append((_status_label("OK", "success"), "Configuration is valid"))
    config_rows.extend(
        (
            _status_label(
                "ERROR" if problem.severity == "error" else "WARNING",
                "error" if problem.severity == "error" else "warning",
            ),
            problem.message,
        )
        for problem in problems
    )

    return (
        StatusSection(
            "Platform",
            (
                ("Platform", platform_info.name),
                ("Machine", platform_info.machine or "unknown"),
                ("Features", ", ".join(platform_info.available_features) or "none"),
                (
                    "Distribution",
                    f"{distro.name} {distro.version}".strip()
                    + f" (package manager: {distro.package_manager})",
                ),
            ),
            ("Field", "Value"),
        ),
        StatusSection(
            "Dependencies",
            tuple(dependency_rows),
            ("Status", "Item"),
            header=True,
            justify_first="left",
        ),
        StatusSection(
            "System dependencies",
            tuple(system_rows),
            ("Tool", "Package", "Status"),
            header=True,
            justify_first="left",
        ),
        StatusSection(
            "Configured endpoints",
            tuple(endpoint_rows),
            ("Name", "Base URL", "Roles", "Models", "Status"),
            header=True,
            justify_first="left",
        ),
        StatusSection(
            "Machine",
            tuple((str(key), str(value)) for key, value in info.items()),
            ("Field", "Value"),
        ),
        StatusSection(
            "Configuration",
            tuple(config_rows),
            ("Status", "Item"),
            header=True,
            justify_first="left",
        ),
    )


def run_doctor() -> int:
    deps = check_dependencies()
    problems = check_config_file()
    console.print(
        status_panel(
            "Private Agent Doctor",
            doctor_sections(),
            subtitle=f"Configuration file: {_config_path()}",
        )
    )
    from agent.context.context_telemetry import (
        configured_context_telemetry,
        print_context_usage,
    )

    context_plan = configured_context_telemetry()
    if context_plan:
        console.print(
            "[muted]Context budget for one turn (plan only, no usage yet):[/muted]"
        )
        print_context_usage(context_plan, console.print, console=console)
    fix_command = system_dependency_fix_command()
    if fix_command:
        console.print(
            "[warning]Missing system dependencies. Install them with:[/warning]"
        )
        console.print(f"  {fix_command}", markup=False)
    if deps["required"]:
        console.print("[warning]Install required Python dependencies with:[/warning]")
        console.print('  python -m pip install -e ".[dev]"', markup=False)
    media_missing = [
        item
        for item in deps["optional"]
        if any(name in item for name in ("faster_whisper", "cv2", "sounddevice", "PIL"))
    ]
    if media_missing:
        console.print("[warning]Install optional media dependencies with:[/warning]")
        console.print('  python -m pip install -e ".[media]"', markup=False)

    if deps["required"]:
        console.print(
            "[error]Install missing required dependencies before running.[/error]"
        )
        return 1
    if any(problem.severity == "error" for problem in problems):
        console.print(
            "[error]Fix the configuration errors above; the app is running on "
            "defaults until they are resolved.[/error]"
        )
        return 1
    return 0


def _config_proposal(target: Path) -> tuple[str, str]:
    """Return the current config text and the recommended replacement text."""
    current_text = ""
    if target.exists() and target.is_file():
        with contextlib.suppress(OSError):
            current_text = target.read_text(encoding="utf-8")

    try:
        from config import parse_config_text

        current_config = parse_config_text(current_text) if current_text.strip() else {}
    except configparser.Error, json.JSONDecodeError, ValueError, OSError:
        current_config = {}
    if not isinstance(current_config, dict):
        current_config = {}

    info = analyze_machine()
    recommended = recommend_config(info)
    settings = recommended.get("settings", {})

    proposed_config = copy.deepcopy(current_config)
    agent_section = proposed_config.get("agent")
    if not isinstance(agent_section, dict):
        agent_section = {}
        proposed_config["agent"] = agent_section
    memory_section = proposed_config.get("memory")
    if not isinstance(memory_section, dict):
        memory_section = {}
        proposed_config["memory"] = memory_section
    memory_keys = {"max_memory_context_tokens"}
    for key, value in settings.items():
        if key in memory_keys:
            memory_section[key] = value
        else:
            agent_section[key] = value

    from config import serialize_config

    proposed_text = serialize_config(proposed_config, target_path=target)
    if proposed_text and not proposed_text.endswith("\n"):
        proposed_text += "\n"
    if not current_text.endswith("\n") and current_text:
        current_text = current_text + "\n"
    return current_text, proposed_text


def doctor_dry_run(path: Path | None = None) -> int:
    """Print the config diff the doctor would apply, without writing it.

    Computes the recommended profile for the current machine and shows a unified
    diff between the existing configuration file and the file that would result
    from applying those recommendations. Nothing is written to disk.
    """
    target = _config_path() if path is None else Path(path)
    current_text, proposed_text = _config_proposal(target)

    diff = list(
        difflib.unified_diff(
            current_text.splitlines(keepends=True),
            proposed_text.splitlines(keepends=True),
            fromfile=str(target),
            tofile=f"{target} (proposed)",
        )
    )
    if not diff:
        console.print("No changes; configuration already matches the recommendation.")
        return 0
    for line in diff:
        console.print(line, end="", markup=False)
    return 0


def apply_recommended_config(path: Path | None = None) -> tuple[Path, Path | None]:
    """Write the recommended profile with a backup and an atomic replace.

    Returns ``(target, backup_path)``; ``backup_path`` is None when no file
    existed before. A read or write failure raises ``OSError`` without
    replacing the current configuration file.
    """
    target = _config_path() if path is None else Path(path)
    original_text = ""
    if target.exists() and target.is_file():
        with contextlib.suppress(OSError):
            original_text = target.read_text(encoding="utf-8")
    _, proposed_text = _config_proposal(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    if target.exists():
        backup = target.with_name(target.name + ".bak")
        backup.write_text(original_text, encoding="utf-8")
    descriptor, temporary_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", text=True
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(proposed_text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, target)
    except BaseException:  # noqa: BLE001 - clean up the temp file, then re-raise
        with contextlib.suppress(OSError):
            os.unlink(temporary_name)
        raise
    return target, backup


# Backwards/alternative names for callers and tests.
run_doctor_dry_run = doctor_dry_run
doctor_dry_run_report = doctor_dry_run
dry_run_doctor = doctor_dry_run


def _read_answer(prompt: str) -> str:
    try:
        return console.input(prompt).strip().lower()
    except EOFError, KeyboardInterrupt:
        return ""


def doctor_interactive(
    path: Path | None = None,
    *,
    assume_yes: bool = False,
) -> int:
    run_doctor()
    info = analyze_machine()
    console.print("\n[bold]Detected machine information:[/bold]")
    for key, value in info.items():
        console.print(f"  {key}: {value}")
    answer = _read_answer(
        confirm_prompt_text("Is this information correct?", default=False, level="info")
    )
    target = _config_path() if path is None else Path(path)
    if answer not in {"y", "yes"}:
        console.print(
            "[warning]Manual config changes cannot be performed from the application. "
            "Please edit the configuration file directly at "
            f"{target}.[/warning]"
        )
        return 0
    rec = recommend_config(info)
    console.print(f"\n[success]Recommended profile:[/success] {rec['profile']}")
    for key, value in rec["settings"].items():
        console.print(f"  {key}: {value}")
    if not assume_yes:
        confirm = _read_answer(
            confirm_prompt_text(
                f"Apply this profile to {target}?", default=False, level="info"
            )
        )
        if confirm not in {"y", "yes"}:
            console.print(
                "[info]Apply these values under the appropriate sections of "
                f"{target}.[/info]"
            )
            return 0
    current_text, proposed_text = _config_proposal(target)
    if current_text.rstrip("\n") == proposed_text.rstrip("\n"):
        console.print("No changes; configuration already matches the recommendation.")
        return 0
    try:
        applied_path, backup = apply_recommended_config(target)
    except OSError as exc:
        console.print(f"[error]Could not write {target}: {exc}[/error]")
        return 1
    console.print(f"[success]Applied recommended profile to {applied_path}.[/success]")
    if backup is not None:
        console.print(f"[info]Previous configuration saved to {backup}.[/info]")
    return 0
