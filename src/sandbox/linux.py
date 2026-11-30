"""Workspace path controls and Linux command risk helpers."""

import logging
import os
import pathlib
import shlex
import shutil
import threading
import uuid

from code_tasks.snapshots import SnapshotError, record_snapshot
from config import SANDBOX_EXTRA_RISKY_PROGRAMS, SANDBOX_EXTRA_SYSTEM_PATHS

_LOGGER = logging.getLogger(__name__)

SNAPSHOT_DIR = pathlib.Path(".agent_snapshots")


class SandboxManager:
    root_dir: pathlib.Path | None = None
    approved_extra_folders: list[pathlib.Path] = []

    @classmethod
    def set_approved_extra_folders(cls, paths) -> list[pathlib.Path]:
        """Configure additional directories the sandbox may read."""
        resolved = []
        for path in paths or []:
            try:
                resolved.append(pathlib.Path(path).expanduser().resolve())
            except (OSError, ValueError):
                continue
        cls.approved_extra_folders = resolved
        return resolved

    @classmethod
    def set_root(cls, path_str: str) -> pathlib.Path:
        """Set the workspace root once, requiring an existing directory."""
        if path_str is None or not str(path_str).strip():
            raise ValueError("Workspace root must be a non-empty path.")
        candidate = pathlib.Path(path_str).expanduser().resolve()
        if not candidate.exists():
            raise FileNotFoundError(f"Workspace root does not exist: {candidate}")
        if not candidate.is_dir():
            raise NotADirectoryError(f"Workspace root is not a directory: {candidate}")
        cls.root_dir = candidate
        return candidate

    @classmethod
    def get_root(cls) -> pathlib.Path:
        """Return the configured workspace root, or fail clearly if unset."""
        if cls.root_dir is None:
            raise RuntimeError(
                "Workspace root is not configured; call SandboxManager.set_root() "
                "during startup."
            )
        return cls.root_dir

    @classmethod
    def get_root_or_none(cls) -> pathlib.Path | None:
        """Return the configured workspace root, or None when unset."""
        return cls.root_dir

    # Optional network access for commands run in the OS sandbox.  It is
    # intentionally disabled by default; callers must explicitly opt in.
    allow_network: bool = False
    network_allowed: bool = False
    _network_lock = threading.RLock()

    @classmethod
    def _coerce_network_permission(cls, value: object) -> bool:
        """Validate an untrusted permission value without accepting truthiness."""
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "enabled"}:
                return True
            if normalized in {"0", "false", "no", "off", "disabled"}:
                return False
        raise ValueError(
            "Sandbox network permission must be a boolean or one of: "
            "true, false, 1, 0, yes, no, on, off."
        )

    @classmethod
    def set_network_allowed(cls, value: object = True) -> bool:
        """Enable or disable network access for sandboxed commands."""
        coerced = cls._coerce_network_permission(value)
        with cls._network_lock:
            cls.allow_network = coerced
            cls.network_allowed = coerced
        return coerced

    # Compatibility aliases for callers/tests that use either name.
    set_network_permission = set_network_allowed
    enable_network = set_network_allowed

    @classmethod
    def disable_network(cls) -> bool:
        return cls.set_network_allowed(False)

    @classmethod
    def is_network_allowed(cls) -> bool:
        """Return the effective, validated sandbox network permission.

        Direct class-attribute assignments can bypass the setter, so validate
        both aliases here and fail closed for any unrecognised value.
        """
        with cls._network_lock:
            allowed = False
            for value in (
                getattr(cls, "allow_network", False),
                getattr(cls, "network_allowed", False),
            ):
                try:
                    if cls._coerce_network_permission(value):
                        allowed = True
                except ValueError:
                    # Any tampered/invalid alias disables the whole permission.
                    return False
            return allowed

    @classmethod
    def validate_path(cls, file_path: str) -> pathlib.Path:
        root_dir = cls.get_root()
        try:
            p = pathlib.Path(file_path)
            raw_target = p if p.is_absolute() else (root_dir / file_path)

            # Strengthen path validation by explicitly resolving all symlinks via os.path.realpath
            real_target_str = os.path.realpath(str(raw_target))
            real_root_str = os.path.realpath(str(root_dir))

            target = pathlib.Path(real_target_str)
            root = pathlib.Path(real_root_str)

            if target.is_relative_to(root):
                return target
            for approved in cls.approved_extra_folders:
                try:
                    if target.is_relative_to(approved):
                        return target
                except ValueError:
                    continue
            raise PermissionError
        except PermissionError:
            raise PermissionError(
                f"Security Violation: Access denied outside workspace root ({root_dir})"
            ) from None


def create_hitl_snapshot(target_path: pathlib.Path) -> pathlib.Path | None:
    """Copy a workspace file into the snapshot directory and record it for undo."""
    if not target_path.exists():
        return None
    root = SandboxManager.get_root().resolve()
    source = target_path.resolve()
    if not source.is_relative_to(root):
        raise PermissionError("Cannot create a snapshot outside the active workspace.")
    snapshot_dir = root / ".agent_snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    if not snapshot_dir.resolve().is_relative_to(root):
        raise PermissionError(
            "Workspace snapshot directory cannot escape the workspace."
        )
    backup_name = f"{target_path.name}_{uuid.uuid4().hex}.bak"
    backup_path = snapshot_dir / backup_name
    shutil.copy2(source, backup_path)
    _record_snapshot_for_undo(root, source, backup_name)
    return backup_path


def _record_snapshot_for_undo(
    root: pathlib.Path,
    source: pathlib.Path,
    backup_name: str,
) -> None:
    """Add the manifest line when a turn is active; never fail the snapshot."""
    from tools import get_tool_context

    context = get_tool_context()
    if not context.session_id or not context.turn_id:
        return
    try:
        record_snapshot(
            root=root,
            target=source,
            backup=backup_name,
            session_id=context.session_id,
            turn_id=context.turn_id,
        )
    except (OSError, ValueError, SnapshotError) as exc:
        _LOGGER.warning(
            "Could not record the snapshot manifest entry for %s: %s",
            source.name,
            str(exc)[:200],
        )


# Config may only add programs here, never remove the built-in ones.
_EXTRA_RISKY_PROGRAMS = frozenset(SANDBOX_EXTRA_RISKY_PROGRAMS)
_ELEVATED_PROGRAMS = frozenset({"sudo", "su", "doas", "pkexec", "runuser"})
_DESTRUCTIVE_PROGRAMS = frozenset({"mkfs", "dd", "shred", "wipefs", "fdisk", "parted"})
_OWNERSHIP_PROGRAMS = frozenset({"chown", "chgrp"})
_WRITING_PROGRAMS = frozenset(
    {"rm", "rmdir", "mv", "tee", "touch", "truncate", "chmod"}
)
# Only the destination (last argument) of these programs is written to.
_COPYING_PROGRAMS = frozenset({"cp", "ln", "install", "rsync"})
_WRAPPER_PROGRAMS = frozenset(
    {"env", "nohup", "nice", "time", "command", "exec", "xargs"}
)
_SHELL_PROGRAMS = frozenset({"sh", "bash", "dash", "zsh"})
_COMMAND_SEPARATORS = frozenset({";", "&", "&&", "|", "||", "|&", "(", ")", "()"})
_REDIRECT_OPERATORS = frozenset({">", ">>", ">|", "&>", "&>>", ">&"})
_HARMLESS_DEVICES = frozenset(
    {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/zero"}
)
_SYSTEM_PATHS = (
    "/etc",
    "/var",
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/boot",
    "/root",
    "/sys",
    "/proc",
    "/dev",
) + tuple(SANDBOX_EXTRA_SYSTEM_PATHS)
_FORK_BOMB = ":(){:|:&};:"
# Builtins that do nothing useful (or fail) when run as a standalone program.
_SHELL_BUILTINS = frozenset(
    {
        "cd",
        "source",
        ".",
        "export",
        "unset",
        "set",
        "alias",
        "pushd",
        "popd",
        "umask",
        "ulimit",
        "eval",
    }
)
_SHELL_EXPANSION_CHARS = frozenset("$`*?[]{}~")
_INPUT_REDIRECT_OPERATORS = frozenset({"<", "<<", "<<<", "<&", "<>"})


def _tokenize_shell_command(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        # Unbalanced quotes: fall back to whitespace splitting so the check
        # still sees the program names instead of silently passing.
        return command.split()


def _split_commands(tokens: list[str]) -> tuple[list[list[str]], list[str]]:
    """Split tokens into simple commands and collect redirect targets."""
    commands: list[list[str]] = [[]]
    redirect_targets: list[str] = []
    expect_target = False
    for token in tokens:
        if expect_target:
            redirect_targets.append(token)
            expect_target = False
        elif token in _COMMAND_SEPARATORS:
            commands.append([])
        elif token in _REDIRECT_OPERATORS:
            expect_target = True
        else:
            commands[-1].append(token)
    return [cmd for cmd in commands if cmd], redirect_targets


def _program_and_args(words: list[str]) -> tuple[str, list[str]]:
    """Skip `VAR=value` prefixes and wrappers such as `env` to find the program."""
    index = 0
    while index < len(words):
        word = words[index]
        name = os.path.basename(word)
        if "=" in word and not word.startswith("-") and name == word:
            index += 1
        elif name in _WRAPPER_PROGRAMS:
            index += 1
            while index < len(words) and words[index].startswith("-"):
                index += 1
        else:
            return name, words[index + 1 :]
    return "", []


def _short_flags(args: list[str]) -> set[str]:
    flags: set[str] = set()
    for arg in args:
        if arg == "--":
            break
        if arg.startswith("-") and not arg.startswith("--"):
            flags.update(arg[1:])
    return flags


def _is_system_path(arg: str) -> bool:
    if not arg.startswith("/"):
        return False
    # normpath keeps a leading "//", so collapse it before comparing.
    path = "/" + os.path.normpath(arg).lstrip("/")
    if path in _HARMLESS_DEVICES:
        return False
    return path == "/" or any(
        path == root or path.startswith(root + "/") for root in _SYSTEM_PATHS
    )


def _is_risky_simple_command(program: str, args: list[str]) -> bool:
    if program in _EXTRA_RISKY_PROGRAMS:
        return True
    if program in _ELEVATED_PROGRAMS:
        return True
    if program in _DESTRUCTIVE_PROGRAMS or program.startswith("mkfs."):
        return True
    if program in _OWNERSHIP_PROGRAMS:
        return True
    if program == "rm" and (_short_flags(args) & {"r", "R"} or "--recursive" in args):
        return True
    if program == "chmod" and (
        "R" in _short_flags(args)
        or "--recursive" in args
        or any(arg.lstrip("0") == "777" or arg in {"a+rwx", "ugo+rwx"} for arg in args)
    ):
        return True
    if program == "find" and (
        "-delete" in args
        or any(
            flag in {"-exec", "-execdir", "-ok", "-okdir"}
            and index + 1 < len(args)
            and os.path.basename(args[index + 1]) in {"rm", "shred"}
            for index, flag in enumerate(args)
        )
    ):
        return True
    if program in _COPYING_PROGRAMS:
        operands = [arg for arg in args if not arg.startswith("-")]
        return bool(operands) and _is_system_path(operands[-1])
    return program in _WRITING_PROGRAMS and any(_is_system_path(arg) for arg in args)


def evaluate_shell_command(command: str) -> bool:
    """Return True when a command looks risky enough to warn about.

    This only adds a warning to the approval prompt; the OS sandbox is the real
    protection. The command is tokenized with `shlex`, so quoted text such as
    `echo "rm -rf /"` and harmless reads such as `ls /usr` are not flagged.
    """
    if _FORK_BOMB in command.replace(" ", ""):
        return True
    commands, redirect_targets = _split_commands(_tokenize_shell_command(command))
    for target in redirect_targets:
        if _is_system_path(target):
            return True
    for words in commands:
        program, args = _program_and_args(words)
        if program in _SHELL_PROGRAMS and "-c" in args:
            script_index = args.index("-c") + 1
            if script_index < len(args) and evaluate_shell_command(args[script_index]):
                return True
        elif program and _is_risky_simple_command(program, args):
            return True
    return False


def shell_command_programs(command: str) -> list[str]:
    """Return the program name of each simple command in a shell command line."""
    commands, _redirect_targets = _split_commands(_tokenize_shell_command(command))
    programs = []
    for words in commands:
        program, _args = _program_and_args(words)
        if program:
            programs.append(program)
    return programs


def requires_shell_interpreter(command: str) -> bool:
    """Return True when a command line needs `bash -c` to run as written.

    Operators (`&&`, `|`, `;`, redirects), builtins such as `cd` or `source`,
    and expansions (`$VAR`, globs, `~`) only work inside a shell; running them
    as a plain argv passes them through as literal arguments.
    """
    tokens = _tokenize_shell_command(command)
    if any(
        token in _COMMAND_SEPARATORS
        or token in _REDIRECT_OPERATORS
        or token in _INPUT_REDIRECT_OPERATORS
        for token in tokens
    ):
        return True
    if any(program in _SHELL_BUILTINS for program in shell_command_programs(command)):
        return True
    return any(char in _SHELL_EXPANSION_CHARS for char in command)
