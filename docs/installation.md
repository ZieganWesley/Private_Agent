# Installation and Run

Private Agent requires Python 3.14.

## Install

Direct install:

```bash
pip install "git+https://github.com/ZieganWesley/Private_Agent.git@main"
```

Source install:

```bash
git clone https://github.com/ZieganWesley/Private_Agent.git
cd Private_Agent
pip install -e .
```

With development tools (tests, linters, extra model runtimes):

```bash
pip install -e ".[dev]"
```

Optional local runtime and RAG extras are `.[ollama]`, `.[rag]`, `.[media]` and
`.[all]`. If you use `uv`, create the environment with `uv venv --python 3.14`
and install with `uv pip install -e ".[dev]"`. The standalone binary does not
include these extras and cannot load packages installed in host Python. Use
the Python install when you need them.

## Run

```bash
private-agent
```

Inside the session, `/` opens the command completion list (up/down move the
highlight, Enter fills the command, Tab completes), `/help` shows help, and
`exit` leaves. See [features.md](features.md) for the input behaviour and
[configuration.md](configuration.md) for every setting.

## Configuration

The first run creates `~/.config/private_agent/private_config.conf` with defaults
and mode `0600`. It uses `[section]` headings and `key = value` lines; arrays and
objects use JSON syntax. A legacy `private_config.json` is migrated on load, and
project overrides stay JSON in `.private_agent/settings.json` and
`settings.local.json`.

Use another file for one session with:

```bash
private-agent --config /path/to/private_config.conf
```

Every key and default is documented in [configuration.md](configuration.md).

## Diagnostics

```bash
private-agent --doctor
```

## UI Check (developer only)

```bash
python scripts/ui_check.py
```

This is a development aid and is not shipped. See [testing.md](testing.md) for
the checks CI runs, including the 2.4 GB virtual-memory limit used for the test
suite on Linux.

## Platform setup

### WSL (Windows)
- Install inside WSL, not on the Windows host. Keep projects on the Linux
  filesystem (e.g. `~/projects`); avoid `/mnt/c`, where filesystem calls are
  slow and file watching is unreliable.
- Bubblewrap is required for sandboxed code tasks:
  ```bash
  sudo apt-get update && sudo apt-get install -y bubblewrap
  ```
- Ollama can run either inside WSL or on the Windows host. If it runs on the
  Windows host, point Private Agent at `http://host.docker.internal:11434`
  (or the host IP from `ip route`); if it runs inside WSL, the default
  `http://localhost:11434` works.
- GPU access from WSL needs the Windows NVIDIA driver plus the WSL CUDA
  runtime; CPU-only Ollama works out of the box.

### macOS
- Install build/runtime dependencies with Homebrew:
  ```bash
  brew install python@3.14
  ```
  Use the Homebrew Python (or a pyenv build) so native extensions compile
  cleanly; the system Python is not supported.
- Sandbox code tasks use the macOS sandbox profile instead of bubblewrap, so
  no extra package is needed.
- If `private-agent` is not found after `pip install -e .`, add the
  Homebrew/Python scripts directory to `PATH` (usually
  `$(python3 -m site --user-base)/bin`).
- Grant Terminal (or your emulator) Full Disk Access if you work with files
  outside your home directory; otherwise file tools may be denied by TCC.

### Termux (Android)
- Install the base packages first:
  ```bash
  pkg update && pkg upgrade
  pkg install python clang make
  ```
- Some native dependencies need a compiler; `clang` covers most wheels.
- Storage access: run `termux-setup-storage` and keep projects under
  `~/storage/shared` or the Termux home, not on removable media.
- Bubblewrap is not available on Android; code-task sandboxing falls back to
  the no-sandbox path, so only run trusted code.
- Memory is tight on phones: keep `ulimit -v 2400000` in mind and avoid
  large RAG indexes on device.
