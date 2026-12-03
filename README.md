# Private Agent

Local-first, privacy-focused terminal AI agent with permission-gated tools,
local RAG, skills, and persistent memory.


[![CodeQL](https://github.com/ZieganWesley/Private_Agent/actions/workflows/github-code-scanning/codeql/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/github-code-scanning/codeql)
[![CI](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CI.yml/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CI.yml)
[![CD](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CD.yml/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CD.yml)

## Quick Start
- Detailed instructions to Install: see [docs/INSTALLATION.md](docs/INSTALLATION.md)
- Run: `private-agent`
- Diagnose: `private-agent --doctor`

## Documentation
- [Installation](docs/INSTALLATION.md)
- [Features](docs/FEATURES.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration](docs/CONFIGURATION.md)
- [Testing](docs/TESTING.md)
- [Performance](docs/PERFORMANCE.md)
- [UI & Accessibility](docs/UI.md)
- [UI Architecture](docs/UI-ARCHITECTURE.md)
- [Release Checklist](docs/RELEASE_CHECKLIST.md)
- [Releasing](docs/RELEASING.md)
- [Audit](docs/AUDIT.md)
- [Profiling Notes](docs/profiling.md)
- [UI Consistency](docs/ui-consistency.md)
- [Debug Logging](docs/debug-logging.md)

## CI and Releases
CI runs lint, blocking MyPy scopes, the import budget, tests, security scans
and the performance benchmark gate. CD derives the next version from
Conventional Commits and publishes the `vX.Y.Z` release with notes and
checksums. See [docs/RELEASING.md](docs/RELEASING.md).

## Agent Context
See [AGENTS.md](AGENTS.md).

## For License & Security
[LICENSE](LICENSE) [SECURITY.md](SECURITY.md)
